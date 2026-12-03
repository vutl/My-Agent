"""docling_max_pages keeps Docling for ordinary papers; longer PDFs get the native fallback."""
from pathlib import Path

import pytest


def make_pdf(path: Path, pages: int) -> Path:
    import pymupdf

    document = pymupdf.open()
    for index in range(pages):
        page = document.new_page()
        page.insert_text((72, 72), f"Page {index + 1} of a long report about traffic forecasting.")
    document.save(path)
    return path


@pytest.mark.parametrize("pages,docling", [(3, True), (40, False)])
def test_docling_runs_only_up_to_the_page_limit(tmp_path, monkeypatch, pages, docling):
    from app.rag import parsers

    called = []
    monkeypatch.setattr(parsers, "_pdf_requires_bounded_fallback", lambda path, count: False)

    original = parsers._parse_pdf_with_docling

    def spy(**kwargs):
        if kwargs.get("docling_max_pages") is not None and len(kwargs["fallback_pages"]) > kwargs["docling_max_pages"]:
            return original(**kwargs)          # returns None before importing Docling
        called.append(True)
        return None
    monkeypatch.setattr(parsers, "_parse_pdf_with_docling", spy)
    parsed = parsers.parse_document(make_pdf(tmp_path / "r.pdf", pages), artifact_dir=tmp_path / "a",
                                    enable_pdf_ocr=False, pdf_page_label_ocr_budget=0, docling_max_pages=30)
    assert bool(called) is docling
    assert parsed.page_count == pages and "long report" in parsed.pages[-1].text
