"""Regression tests for the S3f review findings (synthetic profiles only, the model is a stub)."""
import asyncio
import json
from datetime import date
from types import SimpleNamespace

import pytest

from app.career import answer_store
from app.career.answer_context import (
    excluded, forbidden_claim, job_specific, long_form, question_context, question_eligible,
)
from app.career.answers import AnswerRequest, ScreeningQuestion, answer_questions
from app.career.derived import derived_facts
from app.career.draft_guard import check_sentence, check_sentences, check_short, limits_for, screening_table
from tests.test_career import make_profile

TODAY = date(2026, 12, 22)
JOB = dict(posting_id="alpha", title="Engineer", company="Example")
ABROAD = dict(email="a@example.com", phone="000", location="Somewhere", city="Tokyo", country="Japan")


class Client:
    def __init__(self, raw):
        self.raw, self.calls = raw, []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(message=json.dumps(self.raw))


def text_q(question, input="text", **extra):
    return ScreeningQuestion(ref="q1", question=question, kind="text", input=input, options=[], **extra)


def choice_q(question, options=("Yes", "No"), **extra):
    return ScreeningQuestion(ref="q1", question=question, options=list(options), **extra)


def table(job=None, saved=None, **extra):
    profile = make_profile(**extra)
    return screening_table(profile, derived_facts(profile, today=TODAY), job or JOB, saved or [])


def run(tmp_path, q, items=None, job=None, profile=None, url="https://careers.example/apply?job=alpha"):
    req = AnswerRequest.model_validate(dict(url=url, job=job or JOB, questions=[q.model_dump()], features=["reasoning"]))
    client = Client({"answers": items or []})
    out = asyncio.run(answer_questions(SimpleNamespace(data_dir=tmp_path), profile or make_profile(), req, client,
                                       today=TODAY))["answers"]
    return out[0], client


def item(answer, evidence, **extra):
    return [dict(ref="q1", answer=answer if isinstance(answer, list) else [answer], evidence=evidence,
                 confidence="confident", **extra)]


# ---- 1. status, timing, pay and arrangement questions never reach the model ---------------------------------

@pytest.mark.parametrize("question", [
    "What is your nationality?", "What is your current visa status?", "Are you a permanent resident?",
    "Do you hold a green card?", "What is your citizenship?", "What is your notice period?", "How soon can you join?",
    "What is your earliest possible start?", "What is your current CTC?", "Expected salary package",
    "Can you work from our office 3 days a week?", "Are you comfortable with a hybrid work model?",
    "Are you willing to travel up to 25%?", "Are you able to work overtime when needed?",
    "Are you comfortable with rotating shifts?", "Is your commute under one hour?", "Are you 18 years of age or older?",
])
def test_status_timing_and_arrangement_questions_are_excluded(tmp_path, question):
    for q in (text_q(question), choice_q(question)):
        result, client = run(tmp_path, q, item("Yes", ["job-a"]), profile=make_profile(contact=ABROAD))
        assert client.calls == [] and result["kind"] == "none", (question, result)


def test_commitment_option_is_excluded_and_never_chosen(tmp_path):
    q = choice_q("Can you start within 2 weeks of an offer?", ["Yes, I can start within 2 weeks", "No"])
    assert excluded(q)
    result, client = run(tmp_path, q, item("Yes, I can start within 2 weeks", ["job-a"]))
    assert client.calls == [] and result["kind"] == "none"
    assert excluded(choice_q("Notice", ["I could join after a month", "Other"]))
    assert not excluded(choice_q("Were you able to ship models used by customers?"))


def test_negative_cases_still_reach_the_model(tmp_path):
    for question in ["Have you built hybrid retrieval systems?", "Have you worked on autonomous vehicle detection?",
                     "Which Python packages have you published?"]:
        assert not excluded(choice_q(question)), question


# ---- 2. a saved answer's question is not evidence --------------------------------------------------------------

def test_saved_no_never_supports_a_claim():
    t = table(saved=[dict(question="Have you used Kubernetes in production?", answer=["No"])])
    assert check_sentence("I have used Kubernetes in production.", ["saved:0"], t)[0] is False
    assert check_short("Kubernetes", ["saved:0"], t, text_q("Which orchestration tool do you use most?"))[0] is False


def test_saved_value_must_match_whole_words():
    t = table(saved=[dict(question="Preferred programming language", answer=["Python"])])
    assert check_short("Python", ["saved:0"], t, text_q("Main language?"))[0] is True
    assert check_short("Pyth", ["saved:0"], t, text_q("Main language?"))[0] is False
    affirmed = table(saved=[dict(question="Have you used Docker in production?", answer=["Yes"])])
    assert check_sentence("I have used Docker in production.", ["saved:0"], affirmed)[0] is True


def test_saved_no_never_becomes_choice_yes(tmp_path):
    old = choice_q("Have you used Kubernetes in production?")
    answer_store.save(tmp_path, old.question, old.options, False,
                      question_context(answer_store.key(old.question, old.options)), ["No"])
    result, _ = run(tmp_path, choice_q("Do you have hands-on Kubernetes experience?"), item("Yes", ["saved:0"]))
    assert result["kind"] == "none"


# ---- 3. commitments and sensitive attributes in drafts ---------------------------------------------------------

@pytest.mark.parametrize("sentence", [
    "I would like to start in January.", "I would love to start immediately.",
    "I look forward to joining as soon as possible.", "I look forward to working onsite five days a week.",
])
def test_opinion_commitments_are_dropped(sentence):
    assert check_sentence(sentence, ["opinion"], table())[0] is False


@pytest.mark.parametrize("sentence", [
    "As a woman in engineering, I built a speech emotion model.",
    "I am a permanent resident and built a speech emotion model.",
    "As a first generation immigrant, I built a speech emotion model.",
    "I can join within two weeks after building the speech emotion model.",
])
def test_sensitive_and_commitment_claims_are_dropped(sentence):
    assert forbidden_claim(sentence)
    assert check_sentence(sentence, ["a-1"], table())[0] is False


@pytest.mark.parametrize("sentence", [
    "I would love to join Example and contribute to speech research.", "I am eager to join this team.",
    "I look forward to learning from the team.",
])
def test_plain_interest_is_kept(sentence):
    assert not forbidden_claim(sentence)
    assert check_sentence(sentence, ["opinion"], table())[0] is True


def test_number_words_with_weeks_and_working_claims():
    t = table()
    assert check_sentence("I curated a speech corpus over six weeks with annotation guidelines.", ["a-2"], t)[0] is False
    assert check_sentence("I would love to be working on speech models.", ["opinion"], t)[0] is False
    assert not forbidden_claim("I studied at Example National University.")


# ---- 4. numbers keep their unit; years questions need the matching duration ------------------------------------

def test_duration_numbers_back_only_years():
    t = table()
    assert check_sentence("I led a team of 4 engineers.", ["calc:years:experience"], t)[0] is False
    assert check_sentence("I have 4 years of experience across research and work.", ["calc:years:experience"], t)[0]


def test_timezone_digit_is_not_a_number_whitelist():
    t = table(contact=ABROAD)
    assert t["calc:location"]["numbers"] == set()
    assert check_sentence("I have used Python for 9 years.", ["skills", "calc:location"], t)[0] is False
    assert check_short("UTC+9", ["calc:location"], t, text_q("Your time zone offset"))[0] is True


def test_years_number_input_needs_matching_duration(tmp_path):
    q = text_q("How many years of Python experience do you have?", input="number")
    assert run(tmp_path, q, item("30", ["a-2"]))[0]["kind"] == "none"
    q = text_q("Years of PyTorch experience", input="number")
    assert run(tmp_path, q, item("4", ["calc:years:experience"]))[0]["kind"] == "none"
    q = text_q("How many years of professional experience do you have?", input="number")
    assert run(tmp_path, q, item("4", ["calc:years:experience"]))[0]["kind"] == "guess"


def test_one_tool_years_choice_is_never_confident_from_total(tmp_path):
    q = choice_q("Do you have 3+ years of Python experience?")
    result, _ = run(tmp_path, q, item("Yes", ["calc:years:experience", "skills"]))
    assert result["kind"] == "suggest"
    q = choice_q("Do you have 7+ years of Python experience?")
    assert run(tmp_path, q, item("Yes", ["calc:years:experience", "skills"]))[0]["kind"] == "none"
    q = choice_q("How many years have you used PyTorch?", ["0-1", "2-3", "4-5", "6+"])
    assert run(tmp_path, q, item("2-3", ["calc:years:experience", "skills"]))[0]["kind"] == "suggest"


# ---- 5. a tool-named employer is not evidence ------------------------------------------------------------------

def test_company_named_like_a_tool_needs_evidence():
    t = table(job=dict(title="ML Engineer", company="Databricks"))
    assert check_sentence("At Acme Lab, I built the speech emotion model pipeline on Databricks.",
                          ["job-a", "a-1", "job:post"], t)[0] is False
    assert check_sentence("I would love to join Databricks.", ["opinion", "job:post"], t)[0] is True


def test_company_named_like_a_tool_choice_needs_evidence(tmp_path):
    job = dict(posting_id="alpha", title="ML Engineer", company="Databricks")
    result, _ = run(tmp_path, choice_q("Do you have hands-on Databricks experience?"), item("Yes", ["job-a"]), job=job)
    assert result["kind"] == "suggest"


# ---- 6. other quantity thresholds in a choice --------------------------------------------------------------

def test_quantity_threshold_needs_matching_evidence(tmp_path):
    q = choice_q("Have you managed a team of 10+ engineers?")
    assert run(tmp_path, q, item("Yes", ["job-a"]))[0]["kind"] == "suggest"
    q = choice_q("Have you deployed models on 100+ cameras?")
    assert run(tmp_path, q, item("Yes", ["b-cv-1"]))[0]["kind"] == "guess"


# ---- 7. generic headings and helpers do not make a question job-specific ---------------------------------------

def test_ats_heading_keeps_question_reusable(tmp_path):
    q = choice_q("Do you have a personal GitHub account?", section="Apply for this job",
                 helper="We will only use this to contact you")
    assert not job_specific(q, JOB) and question_eligible(q, JOB)
    answer_store.save(tmp_path, q.question, q.options, False,
                      question_context(answer_store.key(q.question, q.options)), ["Yes"])
    result, client = run(tmp_path, q)
    assert result == dict(ref="q1", answer=["Yes"], kind="saved", reason="confirmed") and client.calls == []
    assert job_specific(choice_q("Why this role?"), JOB)


# ---- 8. old question-scope records never block a page without job identity -------------------------------------

def test_question_scope_record_does_not_block_ineligible_question(tmp_path):
    q = choice_q("How many years of Python experience do you have?", ["0-1", "2-3", "4+"])
    answer_store.save(tmp_path, q.question, q.options, False,
                      question_context(answer_store.key(q.question, q.options)), ["2-3"])
    result, client = run(tmp_path, q, job=dict(), url="https://careers.example/apply")
    assert result["reason"] != "confirmation_required" and client.calls


# ---- 9-12. single-line drafts, long-form detection and minlength -----------------------------------------------

def test_single_line_draft_has_no_line_breaks():
    t = table()
    sentences = [dict(text="I built a speech emotion model.", evidence=["a-1"]),
                 dict(text="I curated a speech corpus with annotation guidelines.", evidence=["a-2"], **{"break": True})]
    limits = dict(max_chars=500, min_chars=0)
    assert "\n" not in check_sentences(sentences, t, limits=limits, model_confidence="confident", paragraphs=False)["text"]
    assert "\n\n" in check_sentences(sentences, t, limits=limits, model_confidence="confident")["text"]


def test_single_line_draft_end_to_end(tmp_path):
    q = text_q("Why do you want to join?")
    sentences = [dict(text="I built a speech emotion model.", evidence=["a-1"]),
                 dict(text="I curated a speech corpus with annotation guidelines.", evidence=["a-2"], **{"break": True})]
    result, _ = run(tmp_path, q, [dict(ref="q1", answer=[], sentences=sentences, confidence="confident")])
    assert result["draft"] and "\n" not in result["answer"][0]


def test_helper_does_not_make_short_field_long_form():
    assert not long_form(text_q("Portfolio URL", helper="Tell us where we can see your work"))
    assert long_form(text_q("Why do you want to join?"))
    assert long_form(text_q("Anything else", input="textarea", section="Tell us more"))


def test_minlength_makes_short_draft_a_suggestion():
    q = text_q("Describe a project", input="textarea", min_length=200)
    limits = limits_for(q)
    assert limits["min_chars"] == 200
    out = check_sentences([dict(text="I built a speech emotion model.", evidence=["a-1"])], table(), limits=limits,
                          model_confidence="confident")
    assert out["outcome"] == "suggest"
    assert limits_for(text_q("Note", max_length=50, min_length=80))["min_chars"] <= 50
