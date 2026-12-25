import hashlib
import json

import pytest

from app.agents.research_report_render import anchor, render
from app.agents.research_synthesis import Synthesis
from app.services.research_report_files import export_report


@pytest.fixture
def example():
    source = dict(id="s", label="W1", title="A manual [W999]", url="https://example.org/one",
                  fetched_at="2026-11-14", content_status="abstract_only", coverage={"complete": False})
    card = dict(id="c", source_id="s", quote="Native passage.", locator="p. 2", confidence="low", stance="contradicts",
                provenance=[dict(origin="native_caption", page=2, asset_id="abc123")])
    result = Synthesis(sections=[dict(title="Practical trade-offs", blocks=[dict(
        text="A cautiously supported interpretation.", kind="inference", card_ids=["c"])], tables=[])],
        overview=[dict(text="An experiment to consider.", kind="proposal", card_ids=["c"])], rejected=[], status="partial")
    return dict(run=dict(question="What should I choose?", language="en", stop_reason="budget"), result=result,
                cards=[card], sources=[source])


@pytest.mark.parametrize("language, status, expected", [
    ("en", "interim", "Verification status: interim."),
    ("en", "partial", "Verification status: partial."),
    ("en", "verified", "Verification status: verified."),
    ("en", "pending-review", "Verification status: pending-review."),
    ("vi", "interim", "Trạng thái kiểm chứng: tạm thời."),
    ("vi", "partial", "Trạng thái kiểm chứng: kiểm chứng một phần."),
    ("vi", "verified", "Trạng thái kiểm chứng: đã kiểm chứng."),
    ("vi", "pending-review", "Trạng thái kiểm chứng: pending-review."),
])
def test_verification_status_in_report_and_appendix(example, language, status, expected):
    example["run"]["language"] = language
    example["result"].status = status
    report, evidence, _ = render(**example)
    assert expected in report.splitlines()
    assert expected in evidence.splitlines()
    assert example["result"].status == status


def test_render_keeps_kinds_coverage_and_bidirectional_audit(example):
    report, evidence, used = render(**example)
    # Kinds are review metadata now: the prose carries no "Interpretation:" / "Proposal:" labels.
    assert "A cautiously supported interpretation." in report and "An experiment to consider." in report
    assert "**Interpretation:**" not in report and "**Proposal:**" not in report
    assert report.index("## Key conclusions") < report.index("Practical trade-offs") < report.index("Verification status")
    assert "(web page; accessed 2026-11-14; abstract only)" in report and "budget" in report and "not a complete answer" in report
    assert "report.md#claim-1" in evidence and "report.md#claim-2" in evidence
    assert "Native passage." in evidence and "native\\_caption" in evidence and "contradicts" in evidence
    assert "Native passage." not in report and "[Evidence appendix](evidence.md)" in report
    assert used == {"c"} and "[W1]" in report and "\\[W999\\]" in report


def test_export_is_self_contained_and_retained_image_survives_scratch(example, tmp_path):
    image = b"test image contents"
    filename = hashlib.sha256(image).hexdigest() + ".png"
    report, evidence, _ = render(**example, images={"abc123": "assets/" + filename})
    files = export_report(workspace=tmp_path, task_id="run", report=report, evidence=evidence, status="partial",
                          assets={filename: image})
    assert f"assets/{filename}" in files.report.read_text()
    assert (files.report.parent / "assets" / filename).read_bytes() == image
    assert json.loads(files.manifest.read_text())["assets"][filename] == hashlib.sha256(image).hexdigest()
    assert export_report(workspace=tmp_path, task_id="run", report=report, evidence=evidence, status="partial",
                         assets={filename: image}) == files
    with pytest.raises(FileExistsError):
        export_report(workspace=tmp_path, task_id="run", report=report, evidence=evidence, status="partial")


def test_image_paths_cannot_be_source_selected(example):
    with pytest.raises(ValueError, match="Unsafe report image"):
        render(**example, images={"abc123": "../../secrets.png"})


def test_report_sources_do_not_include_uncited_reads(example):
    example["sources"].append(dict(id="unused", label="W2", title="Uncited read", url="https://example.org/other"))
    report, evidence, _ = render(**example)
    assert "Uncited read" not in report and "W2" not in report


def test_report_language_and_empty_synthesis_are_explicit(example):
    example["run"]["language"] = "vi"
    example["result"] = Synthesis([], [], [], "partial")
    report, evidence, used = render(**example)
    assert "chưa đủ" in report and "Giới hạn" in report and "Phụ lục bằng chứng" in evidence
    assert not used


def test_export_checks_retained_asset_integrity(example, tmp_path):
    files = export_report(workspace=tmp_path, task_id="run", report="report", evidence="evidence", status="verified",
                          assets={"aa.png": b"image"})
    (files.report.parent / "assets" / "aa.png").write_bytes(b"corrupt")
    with pytest.raises(FileExistsError):
        export_report(workspace=tmp_path, task_id="run", report="report", evidence="evidence", status="verified",
                      assets={"aa.png": b"image"})


def test_source_urls_cannot_export_credentials_or_temporary_paths(example):
    example["sources"][0]["url"] = "https://user:private-secret@example.org/paper"
    report, evidence, _ = render(**example)
    assert "private-secret" not in report + evidence and "embedded credentials" in report
    example["sources"][0]["url"] = "file:///private/tmp/secret-source.pdf"
    report, evidence, _ = render(**example)
    assert "secret-source.pdf" not in report + evidence and "URL unavailable" in report


def test_model_markdown_cannot_override_server_owned_citation_target(example):
    from app.agents.research_synthesis import validate_item, inventory
    malicious = dict(text="A statement.\n\n[W1 ]: /forged-target\n\nFurther prose.", kind="finding", card_ids=["c"])
    item = validate_item(malicious, inventory(example["cards"]))
    example["result"].sections[0]["blocks"] = [item]
    report, _, _ = render(**example)
    assert "\n[W1 ]:" not in report and "\\[W1 \\]:" in report
    assert "[W1]: #source-" in report


def test_same_quote_contexts_both_reach_appendix(example):
    card = example["cards"][0]
    example["cards"].append({**card, "id": "other-condition", "locator": "different measurement"})
    _, appendix, _ = render(**example)
    assert "other-condition" in appendix and "different measurement" in appendix and "p. 2" in appendix


def test_library_reference_destination_is_stable_not_set_iteration_order(example):
    example["sources"][0].update(label="S1", url="library:document")
    example["cards"].append({**example["cards"][0], "id": "a", "locator": "different context"})
    example["result"].sections[0]["blocks"][0]["card_ids"] = ["a"]
    report, _, used = render(**example)
    assert used == {"a", "c"}
    assert "[S1]: #source-" in report


def test_appendix_lists_all_read_and_unreadable_sources_with_links(example):
    states = [("full", "read", "full_text", dict(complete=True)),
              ("abstract", "read", "abstract_only", {}), ("legacy", "read", None, {}),
              ("partial", "read", "partial", dict(pages_total=10, pages_parsed=3)),
              ("failed", "unreadable", None, {})]
    for identity, status, content_status, coverage in states:
        example["sources"].append(dict(id=identity, title=identity + " source", label=None if status == "unreadable" else "W" + str(len(example["sources"]) + 1),
            url=f"https://{identity}.example/source", status=status, content_status=content_status,
            coverage=coverage, fetched_at="2026-11-18"))
    example["sources"].append(dict(id="library", title="Local zero-card source", url="library:stable-document-id", label="S1",
        status="read", coverage={}, fetched_at="2026-11-18"))
    report, appendix, _ = render(**example)
    for identity, *_ in states:
        assert identity + " source" in appendix and f"https://{identity}.example/source" in appendix
        assert identity + " source" not in report
    assert "full-text" in appendix and "abstract-only" in appendix and "partial/unknown coverage" in appendix
    assert "unreadable; uncited" in appendix and "library:stable-document-id" in appendix
    assert "[Source register entry](#source-" in appendix


def test_library_url_cannot_expose_a_temporary_file(example):
    example["sources"][0].update(url="library:/private/tmp/downloaded-secret.pdf", status="read")
    report, evidence, _ = render(**example)
    assert "downloaded-secret" not in report + evidence
    assert "URL unavailable" in report + evidence


@pytest.mark.parametrize("language,label", [("en", "based on a model-generated figure description"),
                                           ("vi", "dựa trên mô tả hình do mô hình tạo")])
def test_generated_qualitative_claim_keeps_visible_provenance(example, language, label):
    example["run"]["language"] = language
    example["cards"][0]["provenance"] = [dict(origin="vision", page=2)]
    report, _, _ = render(**example)
    assert label in report


def test_sources_are_listed_in_numeric_label_order():
    from app.agents.research_report_render import label_order
    labels = ["W10", "W2", "S1", "W1", "W11"]
    assert [x["label"] for x in sorted(({"label": label} for label in labels), key=label_order)] == [
        "S1", "W1", "W2", "W10", "W11"]


def test_key_conclusions_show_how_strong_their_evidence_is(example):
    report, _, _ = render(**example)
    # One abstract-only web source behind the conclusion: weak, said plainly; section claims carry no tag.
    assert "*(Evidence: weak — 0 peer-reviewed/official, 1 other)*" in report
    assert report.count("Evidence:") == 1
    example["sources"][0].update(url="https://ieeexplore.ieee.org/document/1", content_status="full_text")
    second = {**example["sources"][0], "id": "s2", "label": "W2", "url": "https://dl.acm.org/doi/2"}
    example["sources"].append(second)
    example["cards"].append({**example["cards"][0], "id": "d", "source_id": "s2", "quote": "Another passage."})
    example["result"].overview[0]["card_ids"] = ["c", "d"]
    report, _, _ = render(**example)
    assert "Evidence: strong — 2 peer-reviewed/official (2 full text)" in report


def test_limits_tell_unanswered_from_thinly_collected_questions():
    from app.agents.research_report_render import render
    from app.agents.research_synthesis import Synthesis

    sources = [dict(id="s1", label="W1", title="Paper", url="https://example.org/p", kind="web", status="read")]
    cards = [dict(id="c1", source_id="s1", claim="X.", quote="x", locator="")]
    section = dict(id="q1", title="Q1", blocks=[dict(text="Answer.", kind="finding", card_ids=["c1"])], tables=[])
    result = Synthesis([section], [], [], "partial", coverage={"questions": {"q1": "reviewed", "q2": "no_evidence"}})
    questions = [dict(id="q1", text="Which works combine A and B?", status="exhausted"),
                 dict(id="q2", text="Which datasets are used?", status="exhausted")]
    text, _, _ = render(run=dict(question="Q", language="vi", stop_reason="budget"), result=result, cards=cards,
                        sources=sources, subquestions=questions)
    unanswered = text.split("Câu hỏi chưa trả lời được")[1].split("Đã trả lời nhưng")[0]
    thin = text.split("Đã trả lời nhưng bằng chứng còn mỏng")[1]
    assert "Which datasets are used?" in unanswered and "Which works combine" not in unanswered
    assert "Which works combine A and B?" in thin
    assert "Dừng thu thập vì: hết ngân sách thu thập" in text


def test_aya_emphasis_renders_but_stays_bounded_and_out_of_math_and_citations():
    from app.agents.research_report_render import emphasis_spans, math_markdown, typst_text

    text = "Một **POMDP** cần *belief state* với $b_t(s)$; 2*3 và **[W1]** giữ nguyên"
    assert math_markdown(text, emphasis=True) == (
        "Một **POMDP** cần *belief state* với $b_t(s)$; 2\\*3 và \\[W1\\] giữ nguyên")
    typst = typst_text(text, math=True, emphasis=True)
    assert '#strong[#text("POMDP")]' in typst and '#emph[#text("belief state")]' in typst and "#mi(" in typst
    many = " ".join(f"**t{i}**" for i in range(5))
    assert [k for k, _ in emphasis_spans(many) if k] == ["strong"] * 3              # the rest is plain text
    assert "**" not in math_markdown("**a $x$ b**", emphasis=True)                 # a cut span shows no markers
    assert math_markdown("**POMDP**") == "\\*\\*POMDP\\*\\*"                       # source text is never markup


def test_the_pdf_header_carries_aya_portrait_only_when_given():
    from app.agents import research_report_render as render

    captured = {}

    def fake_content(**kwargs):
        return [], render.WORDS["vi"] if hasattr(render, "WORDS") else {}, None, None, None, None, None
    original = render.report_content
    render.report_content = fake_content
    try:
        with_brand = render.render_typst(run={"language": "vi"}, result=None, cards={}, sources={},
                                         brand="assets/abc.png")
        without = render.render_typst(run={"language": "vi"}, result=None, cards={}, sources={})
    finally:
        render.report_content = original
    assert 'image("assets/abc.png"' in with_brand and "[Aya]" in with_brand
    assert "[Aya]" not in without and captured == {}
