"""Keep import-time app initialization away from the user's runtime data."""
from pathlib import Path
import json
import os
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--eval-fixture-root", type=Path,
        help="External, non-production retrieval_eval snapshot for frozen release checks",
    )


def pytest_configure(config):
    # Several endpoint tests import app.main during collection, before fixtures
    # can override settings. Worktrees may symlink data/ to the live library.
    directory = TemporaryDirectory(prefix="aya-backend-tests-")
    patch = pytest.MonkeyPatch()
    patch.setenv("DOTENV_DISABLED", "1")
    patch.setenv("APP_DATA_DIR", directory.name)
    patch.setenv("ASSISTANT_WORKSPACE", str(Path(directory.name) / "workspace"))
    # The research parser takes a host-wide lock in $TMPDIR. Sharing it with a running Aya made tests
    # wait on live parses (and could stall live research behind a test).
    tmp = Path(directory.name) / "tmp"
    tmp.mkdir()
    patch.setenv("TMPDIR", str(tmp))
    from app.core.config import get_settings
    original_connect = sqlite3.connect
    checkout = Path(__file__).resolve().parents[2]

    def isolated_connect(database, *args, **kwargs):
        value = os.fsdecode(database)
        if kwargs.get("uri") and value.startswith("file:"):
            value = unquote(urlsplit(value).path)
        if value != ":memory:":
            path = Path(value).resolve()
            if path.is_relative_to(checkout / "data") or "/My Agent/data/" in str(path):
                raise AssertionError("Tests must never open the production database")
        return original_connect(database, *args, **kwargs)

    patch.setattr(sqlite3, "connect", isolated_connect)
    get_settings.cache_clear()

    def cleanup():
        patch.undo()
        get_settings.cache_clear()
        directory.cleanup()

    config.add_cleanup(cleanup)


@pytest.fixture
def eval_fixture_root(pytestconfig):
    root = pytestconfig.getoption("--eval-fixture-root")
    if root is None:
        pytest.skip("Frozen upstream release check requires --eval-fixture-root (no production data)")
    root = root.expanduser().resolve()
    checkout = Path(__file__).resolve().parents[2]
    if root.is_relative_to(checkout / "data") or "/My Agent/data/" in str(root):
        pytest.fail("Evaluation fixtures must be supplied outside production data/")
    if not root.is_dir():
        pytest.fail(f"Evaluation fixture root does not exist: {root}")
    return root


@pytest.fixture
def public_release_library(eval_fixture_root, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import public_multimodal_eval_lib as library

    root = eval_fixture_root / "public/raw"
    mmlong = root / "github/mmlongbench_doc"
    spiqa = root / "huggingface/spiqa/test-C"
    monkeypatch.setattr(library, "MMLONG_SAMPLES", mmlong / "data/samples.json")
    monkeypatch.setattr(library, "MMLONG_DOCUMENTS", mmlong / "data/documents")
    monkeypatch.setattr(library, "MMLONG_V2_ROOT", root / "github/mmlongbench_doc_v2")
    monkeypatch.setattr(library, "SPIQA_TEST_C", spiqa / "SPIQA_testC.json")
    monkeypatch.setattr(library, "SPIQA_TEST_C_IMAGES", spiqa / "SPIQA_testC_Images.zip")
    monkeypatch.setattr(library, "OFFICIAL_MMLONG_SCORER", mmlong / "eval/eval_score.py")
    monkeypatch.setattr(library, "_MMLONG_MODULE", None)
    return library


@pytest.fixture
def multimodal_library(tmp_path, monkeypatch):
    """Small authored inputs exercise real loaders, ZIP access and adapters."""
    import importlib.util
    from io import BytesIO
    import sys
    from zipfile import ZipFile

    from PIL import Image

    scripts = Path(__file__).resolve().parents[2] / "scripts"
    if str(scripts) not in sys.path:
        monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location(
        "public_multimodal_eval_lib", scripts / "public_multimodal_eval_lib.py"
    )
    library = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, library)
    spec.loader.exec_module(library)
    samples = []
    documents = tmp_path / "documents"
    documents.mkdir()
    for index, modality in enumerate(("Text", "Table", "Figure", "Chart")):
        name = f"document-{index}.pdf"
        (documents / name).write_bytes(b"%PDF-1.7\n% Loader path fixture only\n")
        samples.append({
            "doc_id": name, "question": f"What is the {modality.lower()} label?",
            "answer": f"label-{index}", "answer_format": "Str",
            "evidence_pages": [index + 1], "evidence_sources": [modality],
        })
    sample_path = tmp_path / "samples.json"
    sample_path.write_text(json.dumps(samples))
    v2_root = tmp_path / "v2"
    (v2_root / "data").mkdir(parents=True)
    (v2_root / "data/samples.json").write_text(json.dumps(samples[:-1]))
    artifacts = [
        {"file": "1-Figure1-1.png", "caption": "Figure 1: Authored diagram"},
        {"file": "2-Table1-1.png", "caption": "Table 1: Authored categories"},
    ]
    spiqa_path = tmp_path / "SPIQA_testC.json"
    spiqa_path.write_text(json.dumps({"record": {
        "arxiv_id": "fixture-paper", "paper_title": "Authored adapter fixture",
        "abstract": "A small authored source for offline loader tests.",
        "full_text": [{"section_name": "Method", "paragraphs": [
            "The method diagram is in Figure 1; categories appear in Table 1."
        ]}],
        "figures_and_tables": artifacts,
        "question": ["What does the diagram depict?", "Which categories appear?"],
        "answer": [{"free_form_answer": "fixture diagram"}, {"free_form_answer": "fixture categories"}],
        "referred_figures_tables": [[artifacts[0]["file"]], [artifacts[1]["file"]]],
        "Is_figure_in_evidence": [True, False], "Is_table_in_evidence": [False, True],
    }}))
    archive_path = tmp_path / "SPIQA_testC_Images.zip"
    pixels = BytesIO()
    Image.new("RGB", (32, 24), "white").save(pixels, format="PNG")
    with ZipFile(archive_path, "w") as archive:
        for artifact in artifacts:
            archive.writestr(f"test-C/fixture-paper/{artifact['file']}", pixels.getvalue())
    monkeypatch.setattr(library, "MMLONG_SAMPLES", sample_path)
    monkeypatch.setattr(library, "MMLONG_DOCUMENTS", documents)
    monkeypatch.setattr(library, "MMLONG_V2_ROOT", v2_root)
    monkeypatch.setattr(library, "SPIQA_TEST_C", spiqa_path)
    monkeypatch.setattr(library, "SPIQA_TEST_C_IMAGES", archive_path)
    return library


@pytest.fixture
def public_dataset_root(tmp_path):
    """Authored release-shaped records, not a substitute for pinned benchmarks."""
    import pyarrow as pa
    import pyarrow.parquet as parquet

    root = tmp_path / "public"
    raw = root / "raw"

    def write(path, value, *, jsonl=False):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join(json.dumps(row) + "\n" for row in value) if jsonl else json.dumps(value)
        )

    tasks = []
    mtrag = raw / "github/mtrag"
    for domain in ("clapnq", "cloud", "fiqa", "govt"):
        qrels = "query-id\tcorpus-id\tscore\n"
        queries = []
        for turn in range(3):
            identity = f"{domain}-{turn}"
            queries.append({"_id": identity, "text": f"Authored question about {domain} turn {turn}"})
            qrels += f"{identity}\t{domain}-passage\t1\n"
            tasks.append({
                "task_id": identity, "conversation_id": f"{domain}-conversation",
                "Collection": domain, "turn": turn,
                "Answerability": ["ANSWERABLE" if turn % 2 else "UNANSWERABLE"],
                "input": [{"speaker": "user", "text": f"Question about {domain}?"}],
                "contexts": [{"text": f"Authored reference passage for {domain}."}],
                "targets": [{"text": "Authored reference answer"}],
            })
        # Non-positive qrels must never become relevant passages.
        qrels += f"{domain}-irrelevant\tnegative-passage\t0\n"
        queries.append({"_id": f"{domain}-irrelevant", "text": "Excluded query"})
        base = mtrag / "mtrag-human/retrieval_tasks" / domain
        write(base / f"{domain}_rewrite.jsonl", queries, jsonl=True)
        (base / "qrels").mkdir()
        (base / "qrels/dev.tsv").write_text(qrels)
        un_qrels = mtrag / "mtragun-human/retrieval_tasks/qrels" / f"{domain}.tsv"
        un_qrels.parent.mkdir(parents=True, exist_ok=True)
        un_qrels.write_text(qrels)
    for variant in ("mtrag-human", "mtragun-human"):
        write(mtrag / variant / "generation_tasks/reference.jsonl", tasks, jsonl=True)
    for variant in ("mtrag-human", "mtrag-synthetic"):
        write(mtrag / variant / "conversations/conversations.json", [{
            "conversation_id": "authored", "messages": [{"speaker": "user", "text": "Question"}]
        }])
    write(raw / "github/multichallenge/data/benchmark_questions.jsonl", [{
        "QUESTION_ID": "authored", "CONVERSATION": ["Question"],
    }], jsonl=True)
    for name in ("convfinqa/dev", "sqa/test", "inscit/dev", "doqa/test_cooking",
                 "doqa/test_movies", "doqa/test_travel", "hybridial/test"):
        write(raw / "huggingface/chatrag_bench/data" / f"{name}.json", [{
            "messages": [{"role": "user", "content": "Authored question"}],
            "answers": ["Answer"], "ctxs": [{"text": "Authored context"}],
        }])
    write(raw / "github/mmlongbench_doc/data/samples.json", [{
        "doc_id": "authored.pdf", "question": "Authored question", "answer": "Answer",
    }])
    write(raw / "huggingface/spiqa/test-A/SPIQA_testA.json", {
        "authored": {"qa": [{"question": "Question", "answer": "Answer"}]}
    })
    for split in ("B", "C"):
        write(raw / f"huggingface/spiqa/test-{split}/SPIQA_test{split}.json", {
            "authored": {"question": ["First?", "Second?"], "answer": ["First", "Second"]}
        })
    wildbench = raw / "huggingface/wildbench/v2/test-00000-of-00001.parquet"
    wildbench.parent.mkdir(parents=True)
    parquet.write_table(pa.Table.from_pylist([{
        "id": f"authored-{index}", "primary_tag": "creative" if index % 2 else "reasoning",
        "conversation_input": [{"content": f"Write a short story about a fictional city named Harbor {index}.",
                                "language": "english", "toxic": False, "redacted": False}],
    } for index in range(50)]), wildbench)
    return root


@pytest.fixture
def prepared_public_dataset(public_dataset_root, monkeypatch):
    import sys

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import prepare_public_eval_datasets as preparer

    monkeypatch.setattr(preparer, "PUBLIC_ROOT", public_dataset_root)
    monkeypatch.setattr(preparer, "RAW_ROOT", public_dataset_root / "raw")
    monkeypatch.setattr(preparer, "PREPARED_ROOT", public_dataset_root / "prepared")
    summary = preparer.build_catalog()
    return public_dataset_root, summary


@pytest.fixture(scope="module")
def isolated_catalog(tmp_path_factory):
    """Authored navigation metadata, independent of any installed library.

    Names exercise the existing alias/correction regressions; the content is
    deliberately synthetic and contains no paper results or measurements.
    """
    from app.core.config import get_settings
    from app.db.sqlite import connect, init_db
    from app.services.indexing_service import IndexingService

    root = tmp_path_factory.mktemp("catalog")
    patch = pytest.MonkeyPatch()
    patch.setenv("APP_DATA_DIR", str(root))
    patch.setenv("ASSISTANT_WORKSPACE", str(root / "workspace"))
    get_settings.cache_clear()
    settings = get_settings()
    init_db(settings.sqlite_db_path)
    entries = [
        ("ASPIRE.pdf", []),
        ("KST.pdf", ["KS-Transformer"]),
        ("MSF-SER.pdf", ["FM-MOE"]),
        ("ICASSP_2024___ViSEC.pdf", ["Pitch-fusion"]),
        ("WhiSER.pdf", []),
        ("wav2small.pdf", []),
        ("FROM_SINGLE_TO_MULTI_LABEL_SER__DATASET_AND_MAMBA_BASED_FUSION_MODEL (7).pdf", []),
        ("Robust_Audio-Visual_Fusion_for_Emotion_Recognition.pdf", []),
        ("Multimodal_Recognition_of_Valence_Arousal_and_Domi.pdf",
         ["Multimodal Recognition of Valence Arousal and Dominance"]),
        ("An Effective Local Prototypical Mapping Network for Speech Emotion Recognition.pdf", ["LPMN"]),
        ("9router - npm.pdf", []),
        ("9Router là gì - LLM Gateway cho AI coding tools.pdf", []),
        ("PROJECT_PLAN_ADDENDUM_RAG_AGENT_MEMORY_VISUAL.md", []),
        ("PROJECT_PLAN_ADDENDUM_STORAGE_CATALOG_LANCEDB.md", []),
        ("PROJECT_PLAN_mac_ai_agent.md", []),
        ("demo.md", []),
        ("Copper River Sensor Calibration.md", []),
        ("Orchid Valley Signal Processing.md", []),
        ("Lunar Habitat Thermal Control.md", []),
        ("Birch Forest Network Scheduling.md", []),
    ]
    for index, (filename, keywords) in enumerate(entries):
        source = root / f"source-{index}.md"
        source.write_text(
            f"# Navigation fixture {index}\n\nAuthored catalog metadata.\n"
            + "\n".join(f"The proposed method is named {word}." for word in keywords)
            + "\nBaseline terms: Whisper and Wav2Vec.\n"
        )
        document = IndexingService(settings.sqlite_db_path).index_file(
            source_path=str(source),
            collection_name="navigation" if filename != "demo.md" else "examples",
        )
        with connect(settings.sqlite_db_path) as connection:
            connection.execute(
                "UPDATE documents SET filename = ?, title = ? WHERE id = ?",
                (filename, Path(filename).stem, document.id),
            )
            connection.execute(
                "UPDATE document_cards SET title_guess = ?, keywords_json = ? WHERE document_id = ?",
                (Path(filename).stem, json.dumps(keywords + [
                    "speech", "emotion", "multimodal", "arousal", "valence",
                ]), document.id),
            )
    try:
        yield settings
    finally:
        patch.undo()
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
def offline_report_compiler(request, monkeypatch):
    """Only the dedicated PDF suite invokes Typst; other suites stay offline."""
    if request.node.path.name == "test_research_report_pdf.py":
        return
    from app.services import research_report_files
    from app.services.research_report_pdf import PDFOutcome
    def compile_stub(*, staging, typst, **kwargs):
        (staging / "report.typ").write_text(typst, encoding="utf-8")
        (staging / "report.pdf").write_bytes(b"%PDF offline test compiler")
        return PDFOutcome("available")
    monkeypatch.setattr(research_report_files, "compile_report", compile_stub)


@pytest.fixture(autouse=True)
def offline_figure_check(monkeypatch):
    """Reports never ask the real vision model in tests."""
    from app.agents import research_runner
    monkeypatch.setattr(research_runner, "vision_figure_check", lambda settings: None)


@pytest.fixture(autouse=True)
def offline_venue_lookup(monkeypatch):
    """Research tests never call OpenAlex for published venues."""
    from app.agents import research_runner

    async def none(ids, settings=None, **kwargs):
        return {}
    monkeypatch.setattr(research_runner, "published_venues", none)
    monkeypatch.setattr(research_runner, "venues_by_identity", none)
