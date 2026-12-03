"""Research-only subprocess entry point, reusing the canonical parser and VLM."""
import dataclasses
import json
import os
from pathlib import Path
import signal
import sys
import threading


def _watch_parent(fd):
    # EOF also covers a killed parent. Kill the process group, including any
    # provider threads or parser descendants, before another owner can start.
    try:
        while os.read(fd, 1):
            pass
    finally:
        os.killpg(os.getpgrp(), signal.SIGKILL)


DOCLING_MAX_PAGES = 30


def parse_pdf(path, folder):
    from app.rag.parsers import parse_document
    # Long reports get native text and caption crops, not minutes of layout analysis: the parser is
    # serialised host-wide, so one 70-page report stalled every research worker for four minutes.
    parsed = parse_document(path, artifact_dir=folder / "artifacts", approved_root=folder,
                            enable_pdf_ocr=False, pdf_page_label_ocr_budget=0, docling_max_pages=DOCLING_MAX_PAGES)
    result = dataclasses.asdict(parsed)
    pages = result.get("pages") or []
    sparse = [p["page_number"] for p in pages if len(p["text"].strip()) < 40]
    result["coverage"] = dict(complete=bool(pages) and len(pages) == parsed.page_count and not sparse,
        pages_total=parsed.page_count, pages_parsed=len(pages), sparse_pages=sparse,
        reason="native_only_sparse_pages" if sparse else "native_all_pages",
        tables="structured" if parsed.parser_name == "docling" else "native_caption_fallback",
        vision="separate_optional_stage")
    return result


def describe(request):
    from app.rag.vision import FigureDocumentContext, create_vision_summarizer
    from app.rag.parsers import _merge_vision_quality, _render_page_context_image
    from app.rag.figure_quality import classify_visual_asset
    from app.rag.vision import is_low_signal_figure_asset
    asset = request["asset"]
    metadata = asset["metadata"]
    if (metadata.get("quality_status") == "rejected" or not asset.get("caption") or
            is_low_signal_figure_asset(caption=asset.get("caption"), extraction_method=asset.get("extraction_method"))):
        return {"description": "", "metadata": metadata}
    client = create_vision_summarizer(**request["vision"], dispatch_attempts=1)
    page_image = _render_page_context_image(path=Path(request["pdf"]),
        artifact_dir=Path(request["folder"]) / "artifacts", page_number=asset.get("page_number"))
    context = client.summarize_image_context(Path(asset["image_path"]), caption=asset.get("caption"),
        page_text=request["page_text"], extraction_method=asset.get("extraction_method"),
        document_context=FigureDocumentContext(title=request.get("title"), page_number=asset.get("page_number"),
                                               nearby_text=request["page_text"]), page_image_path=page_image)
    if context is None:
        return {"description": "", "metadata": metadata}
    _merge_vision_quality(metadata, context.to_metadata())
    metadata.update(classify_visual_asset(caption=asset.get("caption"), extraction_method=asset.get("extraction_method"),
                                          bbox=asset.get("bbox"), metadata=metadata).metadata_patch())
    return {"description": context.raw_text, "metadata": metadata}


def main():
    request = json.load(sys.stdin)
    threading.Thread(target=_watch_parent, args=(request["parent_fd"],), daemon=True).start()
    folder = Path(request["folder"])
    try:
        result = (parse_pdf(Path(request["pdf"]), folder) if request["operation"] == "parse" else describe(request))
    except BaseException as exc:
        # Exception strings can contain provider credentials or raw responses.
        from app.services.figure_enrich_service import _is_rate_limit_error
        result = {"error_type": type(exc).__name__, "quota_exhausted": _is_rate_limit_error(str(exc))}
    output = folder / request["output"]
    from app.services.research_workspace import atomic_write_text
    atomic_write_text(output, json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
