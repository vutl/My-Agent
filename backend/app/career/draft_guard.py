"""Code checks on what the answer model writes: every kept sentence or short answer must rest on cited evidence.

The model chooses wording; code decides what survives:
- each sentence cites ids from the screening table (profile, derived facts, saved answers, the job post);
- numbers must be in the cited facts' whitelists (no exemption for numbers in the question or job post);
- tools, names and degrees must appear in the cited texts; one owner (job/project) per sentence;
- nothing about pay, schedule, status or personal attributes (``forbidden_claim``);
- opinion sentences may only state interest, never what the applicant did or knows.
Sentences are kept or dropped whole and trimmed from the end; nothing is cut mid-sentence.
"""
from __future__ import annotations

import re
import unicodedata

from app.career import tailor
from app.career.answer_context import TEXT_MAX, TEXTAREA_MAX, _fold, _plain, forbidden_claim, field_text, stem_text
from app.career.option_match import first_polarity
from app.career.derived import DEGREE_WORDS, _slug, degree_level
from app.services import numeric_grounding

SECOND_NET = True
LABEL_MAX = 160

# Words that are also common English ("express", "spring", "unity") are left out on purpose.
GENERIC_TECH = {
    "python", "java", "javascript", "typescript", "golang", "rust", "scala", "kotlin", "swift", "c++", "c#", "ruby",
    "php", "matlab", "bash", "sql", "nosql", "postgresql", "postgres", "mysql", "sqlite", "mongodb", "redis",
    "elasticsearch", "opensearch", "cassandra", "dynamodb", "bigquery", "snowflake", "redshift", "databricks",
    "spark", "pyspark", "hadoop", "kafka", "airflow", "dbt", "flink", "dask", "pandas", "numpy",
    "scipy", "polars", "scikit learn", "sklearn", "xgboost", "lightgbm", "catboost", "tensorflow", "keras",
    "pytorch", "jax", "onnx", "tensorrt", "cuda", "openvino", "vllm", "tgi", "llama cpp", "ollama",
    "hugging face", "huggingface", "transformers", "langchain", "langgraph", "llamaindex", "lightrag", "rag",
    "retrieval augmented generation", "fine tuning", "finetuning", "lora", "qlora", "peft", "rlhf", "dpo",
    "distillation", "quantization", "prompt engineering", "embeddings", "vector database", "faiss", "milvus",
    "pinecone", "weaviate", "qdrant", "lancedb", "bm25", "llm", "llms", "nlp", "asr", "tts",
    "computer vision", "opencv", "yolo", "diffusion", "gan", "gans", "cnn", "rnn", "lstm", "bert", "gpt",
    "reinforcement learning", "mlops", "llmops", "devops", "docker", "kubernetes", "k8s", "terraform",
    "ansible", "jenkins", "github actions", "gitlab ci", "ci cd", "aws", "gcp", "azure", "sagemaker", "vertex ai",
    "ec2", "s3", "cloud run", "fastapi", "flask", "django", "node js", "nodejs", "react",
    "vue", "angular", "next js", "graphql", "grpc", "rest api", "microservices", "linux", "git", "mlflow",
    "wandb", "weights biases", "kubeflow", "prometheus", "grafana", "tableau", "power bi", 
    "figma", "jira", "unreal", "ros", "arduino", "fpga", "verilog", "tauri", "streamlit",
    "gradio", "rabbitmq", "nginx", ".net", "kafka streams", "etl", "a b testing",
}
NUMBER_WORDS = (r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|half|third|quarter|"
                r"twice|double|triple|hundreds|thousands|millions")
COUNT_NOUNS = r"years?|months?|weeks?|days?|hours?|people|engineers?|members?|projects?|times|users?|customers?|%|percent|x"
NUMBER_WORD = re.compile(rf"\b(?:{NUMBER_WORDS})\b(?:\W+\w+){{0,1}}?\W*(?:{COUNT_NOUNS})(?!\w)", re.I)
MONTH_WORDS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
               "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov",
               "dec", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
PRONOUNS = {"i", "i'm", "i've", "i'd", "i'll", "im", "ive"}
INTEREST = re.compile(
    r"\bi (?:am|m) (?:\w+ )?(?:interested|excited|drawn|eager|keen|curious)\b|\bi would (?:like|love|welcome|enjoy)\b|"
    r"\bi d (?:like|love|welcome)\b|\bappeals to me\b|\bi look forward\b|\binterests me\b|\bexcites me\b|"
    r"\btoi (?:rat )?(?:quan tam|hung thu|mong muon|muon|thich)\b|관심|기대|하고 싶")
CLAIM = re.compile(
    r"\b(?:i|i ve|i m|my|me)\b.*\b(?:have|had|has|bring|built|build|used|use|work\w*|led|lead|developed|deployed|"
    r"shipped|know|experience|expertise|skilled|proficient|familiar|hands on|background|track record|years)\b")
PRIOR_CONTACT = r"\b(?:worked|interned|employed|was|served|consulted)\b.{0,20}\b(?:at|for|with)\b\s*"
LINK = re.compile(r"^\{\{link:(\d+)\}\}$")


def text_cap(q) -> int:
    cap = TEXTAREA_MAX if getattr(q, "input", None) == "textarea" else TEXT_MAX
    limit = getattr(q, "max_length", None)
    return min(cap, limit) if limit else cap


class ScreeningTable(dict):
    """Citable ids -> {text, owner, type, numbers, label}; plus the names used by the owner rule."""

    def __init__(self):
        super().__init__()
        self.parents: dict[str, str] = {}     # project id -> its job id
        self.names: list[tuple[str, str]] = []  # (folded org/project/school name, owner id)
        self.job_names: list[str] = []          # folded company and title of the posting
        self.lexicon: dict[str, str] = {}       # folded term -> original spelling
        self.skill_terms: list[str] = []        # folded profile skill names


def _label(text: str) -> str:
    return " ".join((text or "").split())[:LABEL_MAX]


def screening_table(profile, derived: dict, job, saved_pairs: list[dict]) -> ScreeningTable:
    table = ScreeningTable()
    authorization = {fact.id for fact in profile.work_authorization}
    for key, entry in tailor.grounding(profile).items():
        if key in authorization:
            continue  # visa and authorization facts are never screening evidence
        table[key] = dict(text=entry["text"], owner=entry["owner"], type="profile",
                          numbers=tailor.numbers(entry["text"]), label=_label(entry["text"]))
    for job_entry in profile.experience:
        if job_entry.status == "suggested":
            continue
        table.names.append((_fold(job_entry.org), job_entry.id))
        if key := job_entry.id:
            if key in table:
                table[key]["label"] = _label(" — ".join(filter(None, [job_entry.org, job_entry.role])))
        for project in job_entry.projects:
            table.parents[project.id] = job_entry.id
            table.names.append((_fold(project.name), project.id))
    for project in profile.projects:
        if project.status != "suggested":
            table.names.append((_fold(project.name), project.id))
    for school in profile.education:
        if school.status != "suggested":
            table.names.append((_fold(school.school), school.id))
    table.names = [(name, owner) for name, owner in table.names if len(name) >= 3]
    skills = [item for group in profile.skills for item in group.items]
    if skills:
        text = "; ".join(f"{group.group}: {', '.join(group.items)}" for group in profile.skills)
        table["skills"] = dict(text=text, owner=None, type="profile", numbers=tailor.numbers(text), label="Skills")
    for key, fact in derived.items():
        numbers, tokens = set(fact["numbers"]), []
        value = fact["value"] if isinstance(fact["value"], dict) else {}
        if fact["kind"] in {"location", "language"}:
            # A time-zone offset ("UTC+9") or a level ("B2") is citable only as that whole token, never as a
            # bare number that could back a count or a duration.
            tokens = [t for t in (value.get("utc_offset"), value.get("level")) if t and re.search(r"\d", t)]
            numbers = set()
        table[key] = dict(text=fact["text"], owner=None, type="derived", numbers=numbers, tokens=tokens,
                          label=_label(fact["text"]), unsure=fact["unsure"], lower_bound=fact["lower_bound"],
                          kind=fact["kind"], value=fact["value"])
    for index, pair in enumerate(saved_pairs):
        answer = " ".join(pair["answer"])
        # Only an affirmed yes/no question states something about the applicant; for "No" or a plain value the
        # evidence is the answer alone (the question is just its label).
        affirmed = len(pair["answer"]) == 1 and first_polarity(answer) is True
        table[f"saved:{index}"] = dict(text=f"{pair['question']} {answer}" if affirmed else answer, owner=None,
                                       type="saved", numbers=tailor.numbers(answer), label=pair["question"][:500],
                                       answer=answer)
    title, company = _job_value(job, "title"), _job_value(job, "company")
    table["job:post"] = dict(text=" ".join(filter(None, [title, company])), owner=None, type="job", numbers=set(),
                             label=_label(" at ".join(filter(None, [title, company]))))
    table.job_names = [_fold(name) for name in (company, title) if len(_fold(name)) >= 2]
    table.lexicon = {numeric_grounding._fold(term).strip(): term for term in GENERIC_TECH}
    for item in skills:
        table.lexicon[numeric_grounding._fold(item).strip()] = item
        table.skill_terms.append(numeric_grounding._fold(item).strip())
    job_text = " ".join([title, _job_value(job, "description"), _job_value(job, "text")])
    for token in _tech_tokens(job_text):
        table.lexicon.setdefault(numeric_grounding._fold(token).strip(), token)
    table.lexicon.pop("", None)
    return table


def _job_value(job, key: str) -> str:
    if job is None:
        return ""
    return str((job.get(key) if isinstance(job, dict) else getattr(job, key, "")) or "")


TOKEN = re.compile(r"[A-Za-z0-9][\w.+#/@'’-]*[\w+#]|[A-Za-z0-9]")


def _tech_tokens(text: str) -> set[str]:
    found = set()
    for token in TOKEN.findall(text or ""):
        if re.fullmatch(r"[\d.,/%-]+", token):
            continue
        if (re.search(r"[a-z][A-Z]", token) or (token.isupper() and len(token) >= 2 and token.isalpha())
                or re.search(r"\d", token) or re.search(r"\w[.+#/]\w|[+#]$", token)):
            found.add(token)
    return found


def _contains(haystack: str, needle: str) -> bool:
    needle = needle.strip()
    return bool(needle) and bool(re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", haystack))


# ---- limits -------------------------------------------------------------------------------------------

def limits_for(q) -> dict:
    limits = dict(max_chars=text_cap(q), min_chars=0, max_words=None, min_words=None, max_sentences=None)
    # The page's own minlength: a shorter draft would be refused by the field, so it can never be confident.
    limits["min_chars"] = min(getattr(q, "min_length", None) or 0, limits["max_chars"])
    helper = getattr(q, "helper", "") or ""
    for line in re.split(r"[\n|·]", helper):
        match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*(?:characters|chars|ký tự)?\s*", line, re.I)
        if match and int(match[2]) >= 20 and not (len(match[1]) > 1 and match[1].startswith("0")) \
                and not (int(match[1]) <= 12 and 1900 <= int(match[2]) <= 2100):
            limits["max_chars"] = min(limits["max_chars"], int(match[2]))
    text = _plain(" ".join(filter(None, [q.question, getattr(q, "placeholder", ""), helper])))
    unit_chars, unit_words = r"(?:characters|chars|ký tự)", r"(?:words|từ|단어)"
    maximum = r"(?:max(?:imum)?|up to|no more than|not more than|under|at most|tối đa|최대)\s*:?\s*"
    for number, unit in re.findall(rf"{maximum}(\d+)\s*({unit_chars}|{unit_words}|자)", text):
        _limit(limits, "max", int(number), unit)
    for number, unit in re.findall(rf"(\d+)\s*({unit_chars}|{unit_words}|자)\s*(?:이내|이하)", text):
        _limit(limits, "max", int(number), unit)
    for number, unit in re.findall(rf"\(\s*(\d+)\s*({unit_chars}|{unit_words})\s*(?:max(?:imum)?)?\s*\)", text):
        _limit(limits, "max", int(number), unit)
    minimum = r"(?:min(?:imum)?|at least|no less than|tối thiểu|최소)\s*:?\s*"
    for number, unit in re.findall(rf"{minimum}(\d+)\s*({unit_chars}|{unit_words}|자)", text):
        _limit(limits, "min", int(number), unit)
    if match := re.search(r"\b(\d+)\s*(?:-|–|to)\s*(\d+)\s*sentences?\b", text):
        limits["max_sentences"] = int(match[2])
    elif match := re.search(rf"{maximum}(\d+)\s*sentences?\b|\bin (\d+) sentences?\b", text):
        limits["max_sentences"] = int(match[1] or match[2])
    return limits


def _limit(limits: dict, side: str, number: int, unit: str) -> None:
    if number <= 0:
        return
    words = bool(re.fullmatch(r"words|từ|단어", unit))
    if side == "max":
        if words:
            limits["max_words"] = min(limits["max_words"] or number, number)
        else:
            limits["max_chars"] = min(limits["max_chars"], number)
    elif words:
        limits["min_words"] = max(limits["min_words"] or 0, number)
    else:
        limits["min_chars"] = max(limits["min_chars"], number)


def explicitly_optional(q) -> bool:
    if getattr(q, "required", None) is False:
        return True
    return bool(re.search(r"\boptional\b|khong bat buoc|선택 ?사항|\(선택\)", field_text(q)))


# ---- checks ---------------------------------------------------------------------------------------------

def _owner_ok(cited: list[str], table: ScreeningTable) -> bool:
    owners = {table[key]["owner"] for key in cited if table[key].get("owner")}
    if len(owners) <= 1:
        return True
    projects = {owner for owner in owners if owner in table.parents}
    return len(projects) == 1 and owners - projects == {table.parents[next(iter(projects))]}


def _names_ok(sentence: str, cited: list[str], table: ScreeningTable) -> bool:
    folded = f" {_fold(sentence)} "
    owners = {table[key]["owner"] for key in cited if table[key].get("owner")} | set(cited)
    owners |= {table.parents[o] for o in list(owners) if o in table.parents}
    for name, owner in table.names:
        if f" {name} " in folded and owner not in owners:
            return False
    return True


def _cited_text(cited: list[str], table: ScreeningTable) -> str:
    return numeric_grounding._fold(" ".join(table[key]["text"] for key in cited))


def tech_name(name: str, table: ScreeningTable) -> bool:
    """Is a company or title itself a tool name (Databricks, Snowflake, Hugging Face)?"""
    folded = numeric_grounding._fold(name).strip()
    return any(_contains(folded, term) for term in GENERIC_TECH | set(table.skill_terms) if len(term) > 2)


def strip_job_names(text: str, table: ScreeningTable) -> str:
    """Blank the posting's company and title so they are not checked as applicant claims.

    A name that is itself a tool is blanked only where it plainly names the employer or the role ("at X",
    "join X", "the X role"); "built pipelines on Databricks" still needs cited evidence."""
    for name in table.job_names:
        words = name.split()
        if not words:
            continue
        pattern = r"(?<!\w)" + r"[\W_]+".join(re.escape(w) for w in words) + r"(?!\w)"
        if tech_name(name, table):
            pattern = (rf"(?<!\w)(?:at|join|joining)\s+{pattern}|{pattern}(?='?s?\s+(?:role|position|opening|team|"
                       rf"opportunity|job|posting)\b)")
        text = re.sub(pattern, " ", text, flags=re.I)
    return text


def _terms_ok(sentence: str, cited: list[str], table: ScreeningTable, *, allow_job_names: bool, short: bool) -> str:
    """'' when every tool, entity and degree word is in the cited texts; else a reason code.

    The job post is never evidence for these checks: the company and title are allowed only as names."""
    evidence = _cited_text([key for key in cited if table[key]["type"] != "job"], table)
    if allow_job_names:
        sentence = strip_job_names(sentence, table)
    stripped = numeric_grounding._fold(sentence)
    for term, original in table.lexicon.items():
        if len(term) <= 2:
            present = bool(re.search(r"(?<!\w)" + re.escape(original) + r"(?!\w)", sentence))
        else:
            present = _contains(stripped, term)
        if present and not _contains(evidence, term):
            return "unsupported_term"
    for level, pattern in DEGREE_WORDS:
        if pattern.search(sentence):
            cited_levels = {degree_level(table[key]["text"]) for key in cited}
            cited_levels |= {table[key].get("value", {}).get("level") for key in cited
                             if isinstance(table[key].get("value"), dict)}
            if level not in cited_levels:
                return "degree_mismatch"
            break
    words = [w for w in TOKEN.findall(sentence)]
    job_words = ({w for name in table.job_names if not tech_name(name, table)
                  for w in numeric_grounding._fold(name).split()} if allow_job_names else set())
    for index, word in enumerate(words):
        token = word.replace("’", "'").rstrip(".")
        if re.fullmatch(r"[\d.,%]+", token) or token.casefold() in PRONOUNS:
            continue
        candidate = (re.search(r"[a-z][A-Z]", token) or (token.isupper() and len(token) >= 2 and token.isalpha())
                     or re.search(r"\d", token) or re.search(r"\w[.+#/]\w|[+#]$", token)
                     or (token[:1].isupper() and (index > 0 or short) and token.casefold() not in MONTH_WORDS))
        if not candidate:
            continue
        key = numeric_grounding._fold(token).strip()
        if key in job_words or not key:
            continue
        if not _contains(evidence, key):
            return "unsupported_entity"
    return ""


YEARS_UNIT = re.compile(r"\s*\+?\s*-?\s*(?:full\s+)?(?:years?|yrs?|năm|년)\b", re.I)


def _numbers_ok(sentence: str, cited: list[str], table: ScreeningTable, *, years_implied: bool = False) -> bool:
    """Every number must come from a cited fact's whitelist, keeping its unit.

    Duration numbers (calc:years:*) back only "N years" (or a bare value when the field itself asks for years);
    time-zone offsets and language levels count only as their whole token ("UTC+9", "B2")."""
    text = unicodedata.normalize("NFKC", sentence or "")
    for key in cited:
        for token in table[key].get("tokens", []):
            text = re.sub(r"(?<![\w+])" + re.escape(token) + r"(?![\w:])", " ", text, flags=re.I)
    plain, years = set(), set()
    for key in cited:
        (years if table[key].get("kind") == "years" else plain).update(table[key]["numbers"])
    for match in tailor.NUMBER.finditer(text):
        number = match[0].replace(",", "")
        if number in plain:
            continue
        if number in years and (years_implied or YEARS_UNIT.match(text, match.end())):
            continue
        return False
    return True


def _second_net_ok(sentence: str, cited: list[str], table: ScreeningTable) -> bool:
    if not SECOND_NET or not re.search(r"\d", sentence) or all(key.startswith("calc:") for key in cited):
        return True
    documents = [{"document_id": key, "content": table[key]["text"]} for key in cited]
    return not numeric_grounding.ground_answer_numbers(sentence, documents).unsupported


def _citations(evidence) -> list[str] | None:
    if isinstance(evidence, str):
        evidence = [evidence]
    if not isinstance(evidence, list) or not evidence or not all(isinstance(x, str) for x in evidence):
        return None
    return list(dict.fromkeys(evidence))


def check_sentence(text: str, evidence, table: ScreeningTable) -> tuple[bool, str, bool]:
    """(kept, reason, opinion) for one model sentence."""
    if not isinstance(text, str) or not text.strip():
        return False, "empty", False
    text = " ".join(text.split())
    cited = _citations(evidence)
    if cited is None:
        return False, "no_citation", False
    opinion = "opinion" in cited
    if opinion:
        if any(key not in {"opinion", "job:post"} for key in cited):
            return False, "opinion_with_ids", True
        folded = _fold(text)
        if re.search(r"\d", text):
            return False, "opinion_digits", True
        if NUMBER_WORD.search(text):
            return False, "number_word", True
        if not INTEREST.search(folded) or CLAIM.search(folded):
            return False, "opinion_claim", True
        if forbidden_claim(text):
            return False, "forbidden", True
        if re.search(PRIOR_CONTACT, folded):
            return False, "prior_contact", True
        return (not _terms_ok(text, ["job:post"] if "job:post" in cited else [], table, allow_job_names=True,
                              short=False)), "opinion_terms", True
    if any(key not in table for key in cited):
        return False, "unknown_id", False
    if all(table[key]["type"] == "job" for key in cited):
        return False, "job_only", False
    if not _owner_ok(cited, table):
        return False, "owner_mix", False
    if not _names_ok(text, cited, table):
        return False, "owner_name", False
    if forbidden_claim(text):
        return False, "forbidden", False
    with_job = "job:post" in cited
    for name in table.job_names:
        if with_job and re.search(PRIOR_CONTACT + re.escape(name), _fold(text)):
            return False, "prior_contact", False
    if not _numbers_ok(text, cited, table):
        return False, "unsupported_number", False
    if not _second_net_ok(text, cited, table):
        return False, "second_net", False
    if NUMBER_WORD.search(text):
        return False, "number_word", False
    reason = _terms_ok(text, [key for key in cited if key != "job:post"] + (["job:post"] if with_job else []), table,
                       allow_job_names=with_job, short=False)
    if reason:
        return False, reason, False
    return True, "", False


def _within(text: str, count: int, limits: dict) -> bool:
    return (len(text) <= limits["max_chars"] and (not limits.get("max_words") or len(text.split()) <= limits["max_words"])
            and (not limits.get("max_sentences") or count <= limits["max_sentences"]))


def _join(items: list[dict], paragraphs: bool = True) -> str:
    out = ""
    for index, item in enumerate(items):
        if index:
            # Line breaks only in a textarea: a single-line input strips them and the readback fails.
            out += "\n\n" if item.get("break") and paragraphs else " "
        out += item["text"]
    return out


def check_sentences(sentences, table: ScreeningTable, *, profile=None, job=None, limits: dict, required=None,
                    model_confidence: str = "unsure", optional: bool = False, paragraphs: bool = True) -> dict:
    """Keep supported sentences of a long-form draft. Outcome: confident, suggest or none."""
    items = sentences if isinstance(sentences, list) else []
    kept, removed = [], []
    for index, raw in enumerate(items):
        if not isinstance(raw, dict):
            removed.append((index, "malformed"))
            continue
        ok, reason, opinion = check_sentence(raw.get("text"), raw.get("evidence"), table)
        if ok:
            kept.append(dict(index=index, text=" ".join(raw["text"].split()), opinion=opinion,
                             evidence=_citations(raw.get("evidence")) or [], **({"break": True} if raw.get("break") else {})))
        else:
            removed.append((index, reason))
    while kept and kept[0]["opinion"]:
        removed.append((kept.pop(0)["index"], "opinion_first"))
    while kept and sum(item["opinion"] for item in kept) * 2 > len(kept):
        last = max(i for i, item in enumerate(kept) if item["opinion"])
        removed.append((kept.pop(last)["index"], "opinion_share"))
    failed = len(removed)
    trimmed = 0
    while kept and not _within(_join(kept, paragraphs), len(kept), limits):
        kept.pop()
        trimmed += 1
    text = _join(kept, paragraphs)
    cited = list(dict.fromkeys(key for item in kept for key in item["evidence"] if key not in {"opinion", "job:post"}))
    if not kept:
        return dict(outcome="none", reason="draft_unsupported", text="", cited=[], removed=removed, trimmed=trimmed)
    confident = (model_confidence == "confident" and failed * 2 <= len(items)
                 and len(text) >= (limits.get("min_chars") or 0)
                 and len(text.split()) >= (limits.get("min_words") or 0)
                 and required is not False and not optional
                 and not any(table[key].get("unsure") for key in cited if key in table))
    return dict(outcome="confident" if confident else "suggest", reason="drafted_from_profile", text=text,
                cited=cited, removed=removed, trimmed=trimmed)


DURATION_ASKED = re.compile(
    r"\b(?:how many|number of|no of|total) (?:\w+ )?(?:years?|yrs?|months?)\b|\b(?:years?|yrs?) of\b|\bhow long\b|"
    r"\d+ ?(?:years?|yrs?)\b|\bbao nhieu nam\b|\bso nam\b|몇 년|경력 기간|년차")


def asks_duration(q) -> bool:
    """Does the question ask how long (years of experience, how long, N+ years)?"""
    return bool(DURATION_ASKED.search(stem_text(q)))


def named_skills(question: str, table: ScreeningTable) -> list[str]:
    """Tools the question names (generic tech list and profile skills); the employer in its name role is skipped."""
    text = strip_job_names(question or "", table)
    folded = numeric_grounding._fold(text)
    found = []
    for term in dict.fromkeys([*table.skill_terms, *GENERIC_TECH]):
        term = numeric_grounding._fold(term).strip()
        original = table.lexicon.get(term, term)
        present = (re.search(r"(?<!\w)" + re.escape(original) + r"(?!\w)", text) if len(term) <= 2
                   else _contains(folded, term))
        if present:
            found.append(term)
    return found


def years_basis(q, cited: list[str], table: ScreeningTable) -> tuple[dict | None, str]:
    """Which cited duration answers a years question: (fact, "skill" | "total" | "upper" | "none").

    A question about one tool needs that tool's calc:years:skill:<slug> (a lower bound); total experience is
    only an upper bound there ("upper"), never the answer."""
    keys = [key for key in cited if key.startswith("calc:years:") and key in table]
    skills = named_skills(getattr(q, "question", ""), table)
    if skills:
        wanted = {f"calc:years:skill:{_slug(table.lexicon.get(term, term))}" for term in skills}
        match = [key for key in keys if key in wanted]
        if match:
            return table[match[0]], "skill"
        return (table[keys[0]] if keys else None), "upper"
    if not keys:
        return None, "none"
    return table[keys[0]], "total"


def check_short(answer: str, evidence, table: ScreeningTable, q, *, cap: int | None = None) -> tuple[bool, str, str]:
    """(ok, value, reason) for a short text or number answer; ``value`` has links substituted."""
    if not isinstance(answer, str):
        return False, "", "malformed"
    value = " ".join(unicodedata.normalize("NFC", answer).split())
    cited = _citations(evidence)
    if not value or cited is None or any(key not in table for key in cited):
        return False, "", "unknown_id"
    cap = cap or text_cap(q)
    link = LINK.fullmatch(value)
    if link:
        key = f"calc:link:{link[1]}"
        if key not in cited or key not in table:
            return False, "", "link_not_cited"
        url = table[key]["value"]["url"]
        return (len(url) <= cap), url, "" if len(url) <= cap else "too_long"
    if "{{" in value or "}}" in value:
        return False, "", "malformed_link"
    folded_value = _fold(value)
    for key in cited:
        # Whole words of the saved answer (never its question) or of the job post.
        source = table[key].get("answer", table[key]["text"]) if table[key]["type"] == "saved" else table[key]["text"]
        if table[key]["type"] in {"job", "saved"} and not _contains(_fold(source), folded_value):
            return False, "", "not_verbatim"
    if not _owner_ok(cited, table) or not _names_ok(value, cited, table):
        return False, "", "owner_mix"
    if forbidden_claim(value):
        return False, "", "forbidden"
    if len(value) > cap or len(value) < (getattr(q, "min_length", None) or 0):
        return False, "", "length"
    number_input = getattr(q, "input", None) == "number"
    duration = ((asks_duration(q) and (number_input or bool(re.search(r"\d", value))))
                or (number_input and any(key.startswith("calc:years:") for key in cited)))
    years: list[dict] = []
    if duration:
        # A duration must come from the matching calc:years fact, never from a number in some bullet.
        fact, basis = years_basis(q, cited, table)
        if basis in {"none", "upper"}:
            return False, "", "years_basis"
        years = [fact]
    if getattr(q, "input", None) == "number":
        if not re.fullmatch(r"\d+(?:\.\d+)?", value):
            return False, "", "not_a_number"
        number = float(value)
        decimals_allowed = q.step is not None and float(q.step) != int(q.step)
        if "." in value and not decimals_allowed:
            # A whole-number field: the floor of a cited duration is the only safe integer.
            match = next((fact for fact in years if f"{fact['value']['years']:.1f}" == value), None)
            if not match:
                return False, "", "decimal_not_allowed"
            value, number = str(match["value"]["floor"]), float(match["value"]["floor"])
        if (q.min is not None and number < q.min) or (q.max is not None and number > q.max):
            return False, "", "out_of_range"
        if years and value not in {str(fact["value"]["floor"]) for fact in years} | {
                f"{fact['value']['years']:.1f}" for fact in years}:
            return False, "", "years_mismatch"
    if not _numbers_ok(value, cited, table, years_implied=duration):
        return False, "", "unsupported_number"
    if NUMBER_WORD.search(value):
        return False, "", "number_word"
    reason = _terms_ok(value, cited, table, allow_job_names="job:post" in cited, short=True)
    if reason:
        return False, "", reason
    return True, value, ""
