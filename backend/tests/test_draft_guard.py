"""Sentence and short-answer guards on synthetic profiles; no model is called."""
from datetime import date

import pytest

from app.career.answers import ScreeningQuestion
from app.career.derived import derived_facts
from app.career.draft_guard import check_sentence, check_sentences, check_short, limits_for, screening_table
from tests.test_career import make_profile

TODAY = date(2026, 12, 22)
JOB = dict(title="Speech Engineer", company="Examplify", description="We use Kubernetes and Docker.")


def profile(**extra):
    base = dict(skills=[dict(group="Coding", items=["Python", "PyTorch", "AWS"])],
                work_authorization=[dict(id="auth-1", text="Authorized to work in Exampleland", source="cv")])
    base.update(extra)
    return make_profile(**base)


@pytest.fixture
def table():
    p = profile()
    return screening_table(p, derived_facts(p, today=TODAY), JOB, [dict(question="Do you use Linux daily?", answer=["Yes"])])


def text_q(question="Tell us about your experience", input="textarea", **extra):
    return ScreeningQuestion(ref="q", question=question, kind="text", input=input, options=[], **extra)


def test_table_excludes_work_authorization_and_carries_whitelists(table):
    assert "auth-1" not in table
    assert table["a-1"]["numbers"] == {"91.5"}
    assert table["calc:years:experience"]["type"] == "derived"
    assert table["saved:0"]["type"] == "saved" and table["job:post"]["numbers"] == set()
    assert "calc:today" not in table


def test_supported_sentences_are_kept(table):
    assert check_sentence("I built a speech emotion model reaching 91.5% accuracy on an internal set.", ["a-1"], table)[0]
    assert check_sentence("One of my projects served answers through a FastAPI service.", ["b-rag-2"], table)[0]
    assert check_sentence("At Beta Corp, I improved retrieval Hit@5 to 94% with hybrid BM25 + dense fusion.",
                          ["job-b", "b-rag-1"], table)[0]


@pytest.mark.parametrize("sentence,evidence,reason", [
    ("I built a speech emotion model reaching 50% accuracy.", ["a-1"], "unsupported_number"),
    ("I led a team of 10 engineers on the speech emotion model.", ["a-1"], "unsupported_number"),
    ("My retrieval work served 10,000 users.", ["b-rag-1"], "unsupported_number"),
    ("I spent two years curating a speech corpus with annotation guidelines.", ["a-2"], "number_word"),
    ("I built a speech emotion model.", ["a-99"], "unknown_id"),
    ("I deployed the speech emotion model on Kubernetes.", ["a-1"], "unsupported_term"),
    ("I packaged the speech emotion model with docker.", ["a-1"], "unsupported_term"),
    ("I hold an MSc in Computer Science from Example University.", ["edu-1"], "degree_mismatch"),
    ("I served answers through a FastAPI service on AWS.", ["b-rag-2"], "unsupported_term"),
    ("At Beta Corp, I built a speech emotion model reaching 91.5% accuracy.", ["a-1"], "owner_name"),
    ("I built a speech emotion model and deployed YOLO counting.", ["a-1", "b-cv-1"], "owner_mix"),
    ("I can start immediately on the speech emotion model.", ["a-1"], "forbidden"),
    ("I have 4 years of experience.", ["calc:today"], "unknown_id"),
    ("Across 4 years I grew accuracy by 12%.", ["calc:years:experience"], "unsupported_number"),
    ("I am a Speech Engineer at heart.", ["job:post"], "job_only"),
])
def test_unsupported_sentences_are_dropped(table, sentence, evidence, reason):
    ok, why, _ = check_sentence(sentence, evidence, table)
    assert not ok and why == reason


@pytest.mark.parametrize("sentence,reason", [
    ("I have deep experience with speech systems.", "opinion_claim"),
    ("I am excited to work on 3 products.", "opinion_digits"),
    ("The weather is nice.", "opinion_claim"),
])
def test_opinion_sentences_only_state_interest(table, sentence, reason):
    ok, why, opinion = check_sentence(sentence, ["opinion"], table)
    assert not ok and why == reason and opinion
    assert check_sentence("I am excited about speech research at Examplify.", ["opinion", "job:post"], table)[0]


def test_numbers_from_calc_need_the_whitelist(table):
    assert check_sentence("I have 4 years of work and research experience.", ["calc:years:experience"], table)[0]
    assert not check_sentence("I have 48 months of experience.", ["calc:years:experience"], table)[0]


def test_draft_outcomes(table):
    limits = limits_for(text_q())
    good = dict(text="I built a speech emotion model reaching 91.5% accuracy on an internal set.", evidence=["a-1"])
    good2 = dict(text="I curated a 30-hour speech corpus with annotation guidelines.", evidence=["a-2"])
    bad = dict(text="I led 12 engineers.", evidence=["a-1"])
    interest = dict(text="I am excited about speech research.", evidence=["opinion"])
    result = check_sentences([good, good2, interest], table, limits=limits, model_confidence="confident")
    assert result["outcome"] == "confident" and result["cited"] == ["a-1", "a-2"]
    assert "91.5%" in result["text"] and result["text"].endswith("speech research.")
    assert check_sentences([good, good2], table, limits=limits, model_confidence="unsure")["outcome"] == "suggest"
    assert check_sentences([good, bad, dict(bad)], table, limits=limits, model_confidence="confident")["outcome"] == "suggest"
    assert check_sentences([good], table, limits=limits, model_confidence="confident", optional=True)["outcome"] == "suggest"
    assert check_sentences([good], table, limits=limits, model_confidence="confident", required=False)["outcome"] == "suggest"
    none = check_sentences([bad], table, limits=limits, model_confidence="confident")
    assert none["outcome"] == "none" and none["reason"] == "draft_unsupported"
    first = check_sentences([interest, good], table, limits=limits, model_confidence="confident")
    assert first["text"] == good["text"]


def test_limits_trim_only_trailing_whole_sentences(table):
    sentences = [dict(text="I built a speech emotion model reaching 91.5% accuracy on an internal set.", evidence=["a-1"]),
                 dict(text="I curated a 30-hour speech corpus with annotation guidelines.", evidence=["a-2"], **{"break": True})]
    limits = dict(max_chars=90, min_chars=0, max_words=None, min_words=None, max_sentences=None)
    result = check_sentences(sentences, table, limits=limits, model_confidence="confident")
    assert result["text"] == sentences[0]["text"] and result["trimmed"] == 1
    both = check_sentences(sentences, table, limits=limits_for(text_q()), model_confidence="confident")
    assert both["text"] == sentences[0]["text"] + "\n\n" + sentences[1]["text"]


@pytest.mark.parametrize("extra,key,value", [
    (dict(helper="0/300"), "max_chars", 300),
    (dict(helper="Maximum 300 words"), "max_words", 300),
    (dict(question="In 2–3 sentences, why this team?"), "max_sentences", 3),
    (dict(helper="300자 이내"), "max_chars", 300),
    (dict(question="Describe yourself (150 words)"), "max_words", 150),
    (dict(helper="At least 200 words"), "min_words", 200),
    (dict(max_length=524288), "max_chars", 5000),
    (dict(max_length=800), "max_chars", 800),
])
def test_limits_parsing(extra, key, value):
    assert limits_for(text_q(**extra))[key] == value


@pytest.mark.parametrize("extra", [dict(helper="03/2024"), dict(helper="1/5"), dict(helper="At least 200 words"),
                                   dict(helper="300자")])
def test_limits_not_read_as_maximums(extra):
    limits = limits_for(text_q(**extra))
    assert limits["max_chars"] == 5000 and limits["max_words"] is None


def test_input_caps_and_optional_wording():
    from app.career.draft_guard import explicitly_optional
    assert limits_for(text_q(input="text"))["max_chars"] == 500
    assert explicitly_optional(text_q("Anything else you'd like us to know? (optional)"))
    assert explicitly_optional(text_q("Anything else?", required=False))
    assert not explicitly_optional(text_q("Anything else?"))


def test_short_answers(table):
    q = text_q("Which school did you attend?", input="text")
    assert check_short("Example University", ["edu-1"], table, q) == (True, "Example University", "")
    assert not check_short("Other University", ["edu-1"], table, q)[0]
    assert check_short("Python, PyTorch", ["skills"], table, q)[0]
    assert not check_short("Python, Kubernetes", ["skills"], table, q)[0]
    assert check_short("Speech Engineer", ["job:post"], table, q)[0]
    assert not check_short("Senior Speech Engineer", ["job:post"], table, q)[0]


def test_links_are_substituted_only_when_cited(table):
    q = text_q("GitHub URL", input="text")
    assert check_short("{{link:0}}", ["calc:link:0"], table, q) == (True, "https://example.com/alex", "")
    assert not check_short("{{link:0}}", ["skills"], table, q)[0]
    assert not check_short("https://github.com/someone", ["calc:link:0"], table, q)[0]


def test_number_inputs(table):
    years = table["calc:years:experience"]["value"]
    q = text_q("Years of experience", input="number")
    assert check_short(str(years["floor"]), ["calc:years:experience"], table, q) == (True, str(years["floor"]), "")
    assert not check_short("7", ["calc:years:experience"], table, q)[0]
    decimal = text_q("Years of experience", input="number", step=0.1)
    assert check_short(f"{years['years']:.1f}", ["calc:years:experience"], table, decimal)[0]
    assert check_short("3.8", ["calc:years:experience"], table, q)[1] in {"", "3"}
    assert not check_short("abc", ["calc:years:experience"], table, q)[0]
    bounded = text_q("Years of experience", input="number", max=2)
    assert not check_short(str(years["floor"]), ["calc:years:experience"], table, bounded)[0]
