import asyncio
import json
import shutil
from types import SimpleNamespace

import pymupdf
import pytest

from app.career.profile import Fact, Profile, load_profile, save_profile
from app.career.render import CVPlan, RenderError, render, resolve, typst_source
from app.career.tailor import TailorError, diff_against_master, numbers, rewrites, tailor, validate_plan

needs_typst = pytest.mark.skipif(shutil.which("typst") is None, reason="typst not installed")


def fact(id, text, status="from_cv"):
    return dict(id=id, text=text, source="cv", status=status)


def make_profile(**extra):
    data = dict(
        identity=dict(name="Alex Example", headline="ML Engineer"),
        contact=dict(email="alex@example.com", phone="000", location="Example City",
                     links=[dict(label="GitHub", url="https://example.com/alex")]),
        summaries=[fact("summary-a", "Engineer building speech and retrieval systems.")],
        publications=[dict(id="pub-1", role="First Author", title="A Paper", venue="Conf 2026", date="3/2026")],
        education=[dict(id="edu-1", school="Example University", degree="BSc Computer Science", start="2020", end="2024")],
        experience=[
            dict(id="job-a", org="Acme Lab", role="Research Engineer", start="Jan 2024", end="Present", bullets=[
                fact("a-1", "Built a speech emotion model reaching 91.5% accuracy on an internal set."),
                fact("a-2", "Curated a 30-hour speech corpus with annotation guidelines."),
                fact("a-3", "Led nothing; contributed to code reviews.", status="suggested"),
            ]),
            dict(id="job-b", org="Beta Corp", role="AI Engineer", start="Jan 2023", end="Dec 2023", projects=[
                dict(id="b-rag", name="Document QA", bullets=[
                    fact("b-rag-1", "Improved retrieval Hit@5 to 94% with hybrid BM25 + dense fusion."),
                    fact("b-rag-2", "Served answers through a FastAPI service."),
                ]),
                dict(id="b-cv", name="Vision Counting", bullets=[fact("b-cv-1", "Deployed YOLO counting on 198 cameras.")]),
            ]),
        ],
        projects=[dict(id="p-side", name="Side Project", status="suggested", bullets=[fact("p-side-1", "Wrote a tool.", "suggested")])],
        certifications=[fact("cert-1", "TOEIC 935: 2026"), fact("cert-2", "French DELF B1: 2021")],
        skills=[dict(group="Coding", items=["Python", "PyTorch", "SQL"]), dict(group="Language", items=["English"])],
    )
    data.update(extra)
    return Profile.model_validate(data)


def test_profile_ids_are_unique_and_suggested_facts_are_never_usable(tmp_path):
    profile = make_profile()
    assert "a-3" not in profile.facts() and "p-side-1" not in profile.facts()
    assert "a-3" in profile.facts(usable_only=False)
    with pytest.raises(ValueError):
        make_profile(certifications=[fact("cert-1", "x"), fact("cert-1", "y")])
    save_profile(tmp_path, profile)
    assert (tmp_path / "career" / "profile.json").stat().st_mode & 0o077 == 0
    assert load_profile(tmp_path) == profile


@needs_typst
def test_master_cv_renders_every_usable_fact_and_hides_suggested_ones(tmp_path):
    rendered = render(make_profile(), CVPlan(), tmp_path / "out")
    assert rendered.pages == 1 and rendered.pdf.read_bytes()[:4] == b"%PDF"
    text = " ".join(rendered.text.split())
    for expected in ("Alex Example", "Acme Lab", "Beta Corp", "Document QA", "94%", "TOEIC 935", "Python, PyTorch, SQL"):
        assert expected in text
    assert "Led nothing" not in text and "Side Project" not in text


def make_long_profile(extra_bullets=0):
    """Public, synthetic two-page CV; no personal profile data belongs in fixtures."""
    data = make_profile().model_dump()
    for n in range(3):
        data["experience"].append(dict(
            id=f"long-job-{n}", org=f"Example Engineering Lab {n}", role="Software Engineer",
            start="Jan 2021", end="Dec 2022", bullets=[fact(
                f"long-{n}-{b}",
                f"Delivered component {n}-{b} with documented interfaces and repeatable checks; "
                "validated retrieval evidence and preserved source ownership across follow-up questions.")
                for b in range(5)]))
    data["projects"] = [dict(
        id="public-project", name="Public Research Assistant", role="Developer", start="2025", end="Present",
        bullets=[fact(f"project-{b}",
                      f"Built workflow {b} for document research with source citations, persistent task state "
                      "and recovery checks exercised through isolated fixtures.") for b in range(5)])]
    profile = Profile.model_validate(data)
    profile.projects[0].bullets.extend(Fact(
        id=f"extra-{n}", text=f"Added workflow {n} with repeatable checks for document research, persistent "
        "task state, source citations and recovery on restart.") for n in range(1, extra_bullets + 1))
    return profile


def test_cv_preamble_has_readable_spacing_and_semantic_hanging_bullets():
    source = typst_source(resolve(make_profile(), CVPlan()))
    for expected in ('margin: (x: 0.6in, y: 0.5in)', 'size: 10pt', 'leading = 0.62em',
                     'paragraph-gap = 0.6em', 'bullet-gap = 0.9em', 'section-gap = 1.3em', 'rule-gap = 0.45em',
                     'entry-gap = 1.15em', 'marker: [•]', 'body-indent: 0.55em',
                     'font: ("Times New Roman", "Libertinus Serif")', '#h(1fr)',
                     'h(0.5em) + [|] + h(0.5em)', 'text(style: "italic", body)',
                     'text(weight: "bold", body)'):
        assert expected in source
    assert 'grid(' not in source and 'table(' not in source


def test_standard_sections_order_kinds_and_project_links():
    profile = make_profile(
        experience=[
            dict(id="r1", org="Research One", kind="research"),
            dict(id="w1", org="Work One", projects=[dict(id="nested", name="Nested", role="Lead",
                                                          url="https://example.com/nested/")]),
            dict(id="r2", org="Research Two", kind="research"),
        ],
        projects=[dict(id="side", name="Side", role="Developer", url="http://example.com/side/")],
    )
    assert profile.experience[1].kind == "work"
    with pytest.raises(ValueError):
        make_profile(experience=[dict(id="bad", org="Bad", kind="other")])
    plan = CVPlan(experience=[{"id": "r2"}, {"id": "w1"}, {"id": "r1"}])
    source = typst_source(resolve(profile, plan))
    headings = ['#section("' + title + '")' for title in (
        "Summary", "Education", "Technical Skills", "Experience", "Research Experience",
        "Projects", "Publications", "Certifications")]
    assert [source.index(h) for h in headings] == sorted(source.index(h) for h in headings)
    assert source.index('"Work One"') < source.index('"Research Two"') < source.index('"Research One"')
    assert '#role([#"Lead"#" | "#link("https://example.com/nested/", "example.com/nested")])' in source
    assert '#role([#"Developer"#" | "#link("http://example.com/side/", "example.com/side")])' in source
    profile.section_order = ["research", "unknown", "experience"]
    explicit = typst_source(resolve(profile, plan))
    assert explicit.index('"Research Experience"') < explicit.index('"Experience"')
    assert '#section("Summary")' not in explicit and "unknown" not in explicit


@needs_typst
def test_publications_skills_and_certifications_are_paragraphs(tmp_path):
    profile = make_profile()
    profile.publications[0].summary = "Private publication summary for tailoring"
    profile.certifications[0].emphasis = ["TOEIC 935"]
    rendered = render(profile, CVPlan(), tmp_path / "out")
    source = rendered.source.read_text()
    assert '#par[#strong("First Author")#" - "#"A Paper"#" - "#strong("Conf 2026")#" "#emph("3/2026")]' in source
    assert '#par[#strong("Coding"): #"Python, PyTorch, SQL"]' in source
    assert '#par[#strong("TOEIC 935")#": 2026"#" | "#"French DELF B1: 2021"]' in source
    assert "Private publication summary for tailoring" not in source + rendered.text
    assert "First Author - A Paper - Conf 2026 3/2026" in " ".join(rendered.text.split())
    assert profile.publications[0].summary == "Private publication summary for tailoring"


@needs_typst
@pytest.mark.parametrize("extra_bullets", [0, 14])
def test_long_master_cv_fits_two_pages_without_removing_content(tmp_path, extra_bullets):
    profile = make_long_profile(extra_bullets)
    rendered = render(profile, CVPlan(), tmp_path / "out")
    assert rendered.pages == 2 and rendered.trimmed == []
    text = " ".join(rendered.text.split())
    for f in profile.facts().values():
        assert f.text in text
    assert "Public Research Assistant" in text and "2025 - Present" in text and "Developer" in text
    with pymupdf.open(rendered.pdf) as document:
        lines = [line for block in document[0].get_text("dict")["blocks"]
                 for line in block.get("lines", [])]
    def line_index(prefix):
        return next(i for i, line in enumerate(lines)
                    if "".join(s["text"] for s in line["spans"]).lstrip("• ").startswith(prefix))

    def line_start(prefix):
        return lines[line_index(prefix)]["bbox"][:2]
    # Check actual PDF geometry: wrapped text hangs under text, and bullets have breathing room.
    # Text starts after the marker; the wrapped line aligns with the text, not with the bullet.
    bullet_line = lines[line_index("Delivered component 0-0")]
    text_x = next(span["bbox"][0] for span in bullet_line["spans"] if "Delivered" in span["text"])
    wrapped = lines[line_index("Delivered component 0-0") + 1]["bbox"][:2]
    assert wrapped[0] == pytest.approx(text_x, abs=1.0)
    # Bullets are separated by more than one line pitch.
    first, second = line_start("Built a speech"), line_start("Curated a")
    assert second[1] - first[1] >= 15


@needs_typst
def test_an_overlong_cv_tries_compact_spacing_then_trims_and_reports_bullets(tmp_path):
    long_bullets = [fact(f"a-{n}", f"Bullet number {n} " + "with a long explanation of the work " * 6) for n in range(40)]
    profile = make_profile(experience=[dict(id="job-a", org="Acme Lab", role="Engineer", bullets=long_bullets)])
    rendered = render(profile, CVPlan(), tmp_path / "out", max_pages=1)
    assert rendered.pages == 1 and rendered.trimmed
    assert all(item.startswith("Acme Lab: Bullet number") for item in rendered.trimmed)
    assert "Bullet number 0 " in rendered.text  # the most important (first) bullets stay


def test_plan_validation_keeps_only_what_the_profile_supports():
    profile = make_profile()
    raw = {
        "headline": "Principal Scientist",                                    # not one of the profile's titles
        "summary": {"text": "Speech engineer with 10 years of experience.", "fact_ids": ["summary-a"]},
        "experience": [
            {"id": "job-a", "bullets": [
                {"text": "Built speech emotion models (91.5% accuracy).", "fact_ids": ["a-1"]},
                {"text": "Improved retrieval Hit@5 to 94%.", "fact_ids": ["b-rag-1"]},     # another employer's fact
                {"text": "Curated a 300-hour corpus.", "fact_ids": ["a-2"]},              # number changed
                {"text": "Led the team.", "fact_ids": ["a-3"]},                           # suggested fact
            ]},
            {"id": "job-b", "projects": [{"id": "b-rag", "bullets": [
                {"text": "Raised Hit@5 to 94% using hybrid BM25 and dense retrieval.", "fact_ids": ["b-rag-1"]}]}]},
            {"id": "job-z", "bullets": [{"text": "Invented job.", "fact_ids": []}]},
        ],
        "skills": {"Coding": ["Python", "Kubernetes"], "Retrieval": ["BM25"]},
        "section_order": ["experience", "skills", "bogus"],
        "publications": ["pub-1", "pub-x"], "certifications": ["cert-1", "a-1"],
    }
    plan, report = validate_plan(profile, raw)
    assert plan.headline is None and plan.summary is None                   # '10' is not in the facts
    job_a, job_b = plan.experience
    assert [b.text for b in job_a.bullets] == [
        "Built speech emotion models (91.5% accuracy).", "Curated a 30-hour speech corpus with annotation guidelines."]
    assert [p.id for p in job_b.projects] == ["b-rag"]                       # the vision project was dropped
    assert plan.skills == {"Coding": ["Python"], "Retrieval": ["BM25"]}       # BM25 appears in a fact
    assert report["dropped_skills"] == ["Kubernetes"]
    assert plan.section_order[:2] == ["experience", "skills"] and "bogus" not in plan.section_order
    assert plan.publications == ["pub-1"] and plan.certifications == ["cert-1"]
    reasons = " ".join(r["reason"] for r in report["rejected"])
    assert "cites no fact of this job" in reasons and "numbers not in the facts" in reasons
    assert numbers("~4s (avg. 4–9s), 1,200 items") == {"4", "9", "1200"}


def test_a_job_the_model_left_out_still_appears_with_its_facts():
    plan, _ = validate_plan(make_profile(), {"experience": []})
    assert [j.id for j in plan.experience] == ["job-a", "job-b"]
    assert plan.experience[0].bullets[0].fact_ids == ["a-1"] and plan.experience[1].projects is None


class Client:
    def __init__(self, verdict):
        self.verdict, self.calls = verdict, []

    async def chat(self, *, model, messages, temperature, num_predict, response_format):
        system, user = messages[0]["content"], messages[1]["content"]
        self.calls.append((model, system[:20]))
        if system.startswith("You read a job posting"):
            assert "<job_posting>" in user
            value = dict(title="Speech Engineer", company="Gamma AI", must_have=["speech"], nice_to_have=[])
        elif system.startswith("You tailor"):
            sent = json.loads(user)
            assert "alex@example.com" not in user and "a-3" not in user         # no contact data, no suggested facts
            assert sent["job"]["company"] == "Gamma AI"
            value = {"headline": "Research Engineer",
                     "summary": {"text": "Engineer building speech systems.", "fact_ids": ["summary-a"]},
                     "experience": [{"id": "job-a", "bullets": [
                         {"text": "Led a speech emotion model to 91.5% accuracy.", "fact_ids": ["a-1"]}]}],
                     "skills": {"Coding": ["Python"]}, "notes": "Emphasised speech."}
        else:
            items = json.loads(user)["items"]
            value = {"verdicts": [{"id": i["id"], "supported": self.verdict(i)} for i in items]}
        return SimpleNamespace(message=json.dumps(value))


@needs_typst
def test_tailor_reverts_unsupported_rewordings_and_writes_the_application_files(tmp_path):
    client = Client(lambda item: not item["line"].startswith("Led"))
    result = asyncio.run(tailor(profile=make_profile(), job_text="Speech engineer wanted. " * 20, client=client,
                                plan_model="sol", analyze_model="luna", out_root=tmp_path))
    assert [c[0] for c in client.calls] == ["luna", "sol", "sol"]
    assert result.plan.experience[0].bullets[0].text == "Built a speech emotion model reaching 91.5% accuracy on an internal set."
    assert result.plan.summary.text == "Engineer building speech systems."
    assert result.report["reverted"] and result.report["verified_rewrites"] == 1
    assert result.directory.parent.name == "gamma-ai--speech-engineer"
    for name in ("resume.pdf", "resume.typ", "job.json", "job.txt", "plan.json", "report.json", "meta.json"):
        assert (result.directory / name).is_file()
    meta = json.loads((result.directory / "meta.json").read_text())
    assert meta["pdf_sha256"] == result.rendered.sha256 and "a-1" in meta["fact_ids"]
    assert any(line.startswith("dropped: Curated") for line in diff_against_master(make_profile(), result.plan))


def test_tailor_refuses_a_posting_too_short_to_read():
    with pytest.raises(TailorError):
        asyncio.run(tailor(profile=make_profile(), job_text="Engineer wanted", client=None, plan_model="m",
                           analyze_model="m", out_root=None))


def test_rewrites_lists_only_changed_wording():
    profile = make_profile()
    plan, _ = validate_plan(profile, {"experience": [{"id": "job-a", "bullets": [
        {"text": "Built a speech emotion model reaching 91.5% accuracy on an internal set.", "fact_ids": ["a-1"]},
        {"text": "Curated a 30-hour corpus.", "fact_ids": ["a-2"]}]}]})
    assert [item["id"] for item in rewrites(profile, plan)] == ["job-a#1"]


def test_old_profile_roundtrip_keeps_private_fields_out_of_cv_content(tmp_path):
    from app.career.render import resolve

    profile = make_profile(self_id=dict(gender="private gender", ethnicity="private ethnicity"), study_mode="private study mode")
    save_profile(tmp_path, profile)
    assert load_profile(tmp_path) == profile
    content = str(resolve(profile, CVPlan()))
    assert "private gender" not in content and "private ethnicity" not in content and "private study mode" not in content
    old = make_profile().model_dump(exclude={"languages", "self_id", "study_mode"})
    restored = Profile.model_validate(old)
    assert restored.version == 1 and restored.languages == [] and restored.study_mode == ""


@needs_typst
def test_emphasis_is_bold_in_the_cv_only(tmp_path):
    profile = make_profile()
    fact = profile.experience[0].bullets[0]
    phrase = fact.text.split()[1]
    fact.emphasis = [phrase, "not in the text"]
    rendered = render(profile, CVPlan(), tmp_path / "out")
    assert f'#strong("{phrase}")' in rendered.source.read_text()
    assert "**" not in rendered.text and fact.text in " ".join(rendered.text.split())
    with pymupdf.open(rendered.pdf) as document:
        spans = [span for page in document for block in page.get_text("dict")["blocks"]
                 for line in block.get("lines", []) for span in line["spans"]]
    assert any(phrase in span["text"] and span["flags"] & 16 for span in spans)  # bold font flag
