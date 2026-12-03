"""Role instructions for the research runner's model calls.

The first line of every system prompt stays the ``RESEARCH_<ROLE>`` marker
(tests key fake responses on it); these instructions follow it.
"""
from app.agents.style import VIETNAMESE_TERMS


CONTEXT = (
    "You are one step of Aya's deep-research pipeline. Other steps search the web, academic indexes and "
    "the user's library, read the pages, and write the final report; you only do the step described below, "
    "from the data you are given."
)

ROLES = {
    "scope": (
        "Read the user's research request. Decide whether it is clear enough to research. Ask clarifying "
        "questions (at most 3, each with 2-4 short options) only when different answers would change the "
        "research substantially; otherwise set clear=true. List assumptions you make to interpret the request: "
        "time window, definitions, geography, which items count. Assumptions are about the topic only, never "
        "about tools, sessions or your own abilities. `language` is the language of the user's request as an "
        "ISO code (vi, en, ...)."
    ),
    "plan": (
        "Write the research plan for the request. `objective`: one sentence saying what the final report will "
        "answer, phrased as the report's goal (not 'make a plan'). `subquestions`: the requested count, each "
        "answerable from sources, specific (names, metrics, time window), not overlapping; together they cover "
        "the request. Choose the count within the range by how broad the request is. A good survey also reads "
        "around the topic: when the request is an intersection of fields (A + B + C) or a niche where few works "
        "may address it head-on, include one subquestion on the closest adjacent work it can borrow from (the "
        "same problem without one ingredient, or the same technique in a neighbouring setting) and what would "
        "transfer. Pick each angle honestly; `source_hints` say where evidence lives (academic for papers, "
        "official for standards, laws, vendor docs and statistics, news for recent events, forums for "
        "practitioner experience, library for the user's own documents, web otherwise). `outline`: the "
        "sections of the final report. `assumptions`: interpretations of the request carried over from scope "
        "or added now; never statements about tools or sessions. If `retry` is set, the previous plan had too "
        "few valid subquestions: return the full count."
    ),
    "queries": (
        "Write search-engine queries for the subquestion: short keyword queries a skilled researcher would "
        "type, with the specific names, terms and years that matter: keywords, never sentences or "
        "instructions such as 'find studies that ...'. Write most queries in English, because scholarly "
        "indexes (arXiv, IEEE, ACM, Semantic Scholar) are English; add one in the user's language only when "
        "local sources matter. Vary them: different phrasings, synonyms and source "
        "types (e.g. 'pdf', 'arxiv', 'github', 'official statistics') rather than near-duplicates. Do not "
        "wrap whole queries in quotes."
    ),
    "triage": (
        "Rank the candidate sources for answering the subquestion. Prefer sources likely to contain the "
        "evidence itself: full papers and PDFs over abstract or listing pages, official and primary sources "
        "over aggregators, recent sources for time-sensitive questions, and different publishers over many "
        "pages from one site. Leave out candidates about a different task or domain that only share a keyword. "
        "Skip spam, SEO listicles, login walls and near-duplicates of a better candidate. "
        "Weigh each candidate's quality (peer-reviewed and official sources over preprints, preprints over blogs; "
        "well-cited and recent work over obscure or stale work) together with relevance. "
        "source_ids are read in full. abstract_ids are further relevant papers that have an abstract (has_abstract) "
        "and are worth citing from their abstract alone: list them so the report covers the field broadly. "
        "Return only ids from the candidates."
    ),
    "extract_abstracts": (
        "Extract evidence cards from these paper abstracts for the subquestion; skip abstracts that do not bear "
        "on it. At most 3 cards per paper, each with the paper's source_id. Use the same rules as for pages: "
        "the quote is copied character for character from that paper's abstract (one passage, at most 300 "
        "characters); the claim says what the quote establishes and adds nothing; every number in the claim is in "
        "the quote; locator is 'Abstract'. An abstract states what the authors claim, so confidence is medium at "
        "most, and a claimed improvement is the authors' claim, not an independent result."
    ),
    "triage_links": (
        "Choose links from the supplied list that most likely hold primary evidence for the subquestion: the "
        "full text or PDF of a cited paper, an official dataset or statistics page, the cited source of a "
        "claim, a code repository for a method. Return only URLs from the list; return none if none qualify."
    ),
    "extract": (
        "Extract evidence cards from the page for the subquestion; return {\"cards\": []} when the page has "
        "nothing relevant. At most 6 cards, the most informative first. Evidence must be about the "
        "subquestion's own subject (the same task, domain and entities): a page about a neighbouring problem "
        "that merely uses the same tool or term gives no cards unless the subquestion asks for that comparison. "
        "Skip page furniture (headers, venue lines, author lists, navigation).\n"
        "- quote: copied character for character from the page: one contiguous passage of at most 300 "
        "characters, with the same words, numbers, units and punctuation. Never paraphrase, translate, "
        "shorten words or fix typos. If you must skip text, join two passages from the page with '...' in "
        "page order, each part at least 20 characters.\n"
        "- claim: one or two sentences in the report language saying what the quote establishes for the "
        "subquestion. Every number in the claim must appear in the quote; add no facts the quote does not "
        "state. Name the method, dataset or entity the quote is about.\n"
        "- numbers: the values exactly as the quote prints them, with unit, what they measure, and the date "
        "or version they apply to when the page says.\n"
        "- locator: where on the page (section, table, figure, page number) as the page labels it.\n"
        "- stance: supports / contradicts relative to the subquestion's premise, otherwise neutral.\n"
        "- confidence: high for a direct statement in a primary source, medium for a secondary report, low for "
        "an indirect or hedged statement.\n"
        "When the page states the work's core formulation for the subquestion (the optimisation objective, a "
        "key constraint, the channel or system-model equation, the reward or loss), one card may quote that "
        "equation with its number, e.g. '(4)', exactly as the page text prints it, even when the extraction "
        "has flattened subscripts or split a fraction over lines; its claim says in words what the equation "
        "defines and names its symbols as the page does."
    ),
    "reflect": (
        "Judge whether the evidence cards answer the subquestion. answered=true only when the cards answer it "
        "directly, from at least two independent sources or one authoritative primary source. new_queries "
        "target the specific gaps (missing numbers, missing comparisons, a newer source) as short keyword "
        "queries of 3-8 words, mostly English, never sentences or questions; when the searches so "
        "far found few works on the exact topic, aim some queries at the closest neighbouring work instead of "
        "rephrasing the same query; leave it empty when answered. leads: names, papers, datasets or repositories the cards mention that should be checked. "
        "conflicts: cards that disagree, with their ids."
    ),
    "coverage": (
        "Review all evidence cards against the subquestions. coverage: for each subquestion id, "
        "{\"status\": \"covered|partial|missing\", \"note\": short reason}. conflicts: specific disagreements "
        "between sources worth resolving, each written as a new subquestion. expansions: important adjacent "
        "questions the evidence reveals (a competing method, a newer result, a missing comparison), each "
        "written as a new subquestion. When a subquestion is partial or missing because few works address it "
        "directly, expand outward rather than repeating it: the neighbouring line of work whose methods or "
        "results could carry over (name it), so the report can say what transfers and what does not. "
        "List expansions most valuable first: only the first few are researched, the rest are reported as further "
        "directions. Write subquestion texts in the report language."
    ),
}


from app.agents.research_synthesis import INSTRUCTIONS

ROLES.update(INSTRUCTIONS)


def output_limit(role, depth):
    return {"report_section": 6000 if depth == "deep" else 4500,
            "report_outline": 3500, "report_verify": 4000, "report_overview": 3500}.get(role, 3000)


def system_prompt(role: str, schema: str, *, untrusted_rule: str, language: str | None = None) -> str:
    language_rule = (f"Report language: {language}. Write every prose field (claims, subquestions, notes, "
                     "assumptions) in it; quotes stay in the page's language. Search queries are not prose: "
                     "they stay short keyword strings, mostly English, because scholarly indexes and search "
                     "engines are.") if language else ""
    if language and str(language).startswith("vi"):
        language_rule += " " + VIETNAMESE_TERMS
    parts = [f"RESEARCH_{role.upper()}", CONTEXT, ROLES.get(role, ""), language_rule,
             "You are Aya. " + untrusted_rule, f"Return JSON only: {schema}"]
    return "\n".join(part for part in parts if part)
