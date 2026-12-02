"""Additive full-text checkpoints, charged dispatches and recoverable image retention."""
import hashlib
import json
import logging
import os
import re
from pathlib import Path
import shutil

from app.db.sqlite import connect
from app.services.research_workspace import atomic_write_text, cache_path, owned_path, remove_scratch, task_path, workspace_lease

logger = logging.getLogger(__name__)

FIGURE_DEFAULTS = dict(figure_papers=3, figure_calls_per_paper=4, figure_calls=8)
FULLTEXT_SCHEMA = """
CREATE TABLE IF NOT EXISTS research_assets (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES research_runs(task_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES research_sources(id) ON DELETE CASCADE,
    revision TEXT NOT NULL, page INTEGER, caption TEXT, image_path TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}', description TEXT,
    state TEXT NOT NULL DEFAULT 'pending', retained_path TEXT,
    promotion_state TEXT NOT NULL DEFAULT 'none', image_hash TEXT
);
CREATE TABLE IF NOT EXISTS research_dispatches (
    asset_id TEXT PRIMARY KEY REFERENCES research_assets(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES research_runs(task_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES research_sources(id) ON DELETE CASCADE,
    model TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'reserved'
);
CREATE TABLE IF NOT EXISTS research_source_urls (
    task_id TEXT NOT NULL REFERENCES research_runs(task_id) ON DELETE CASCADE,
    url TEXT NOT NULL, source_id TEXT NOT NULL REFERENCES research_sources(id) ON DELETE CASCADE,
    PRIMARY KEY(task_id,url)
);
"""


def migrate_fulltext(connection):
    from app.db.sqlite import _add_missing_columns
    connection.executescript(FULLTEXT_SCHEMA)
    _add_missing_columns(connection, "research_runs", {
        "cleanup_completed": "INTEGER NOT NULL DEFAULT 0",
    })
    _add_missing_columns(connection, "research_sources", {
        "content_status": "TEXT NOT NULL DEFAULT 'abstract_only'",
        "acquisition": "TEXT NOT NULL DEFAULT 'unverified_html'",
        "coverage_json": "TEXT NOT NULL DEFAULT '{}'",
        "processing": "TEXT NOT NULL DEFAULT 'pending'", "revision": "TEXT", "spans_path": "TEXT", "pdf_url": "TEXT",
        "pdf_attempts_json": "TEXT NOT NULL DEFAULT '[]'",
        # Scholarly metadata from the search hit (venue, year, citations, DOI, abstract) for quality and breadth.
        "meta_json": "TEXT NOT NULL DEFAULT '{}'",
    })
    _add_missing_columns(connection, "research_cards", {"provenance_json": "TEXT NOT NULL DEFAULT '[]'"})


class FulltextStoreMixin:
    def merge_source_checkpoints(self, connection, winner, loser):
        """Caller holds the workspace lease and DB transaction; keep citation IDs.

        Copy before changing pointers, leaving originals until terminal cleanup so
        a failed transaction can be replayed. Namespace imported files to avoid
        collisions between independently parsed sources.
        """
        from app.rag.artifact_io import write_artifact_bytes
        old_folder, folder = self.source_folder(loser), self.source_folder(winner)
        imported = owned_path(folder, "merged-" + loser["id"])

        def relocated(value):
            if not value:
                return value
            original = Path(value)
            relative = original.relative_to(old_folder)
            owned_path(old_folder, *relative.parts)
            return str(owned_path(imported, *relative.parts))

        if old_folder.exists():
            for directory, dirs, files in os.walk(old_folder, followlinks=False):
                for name in dirs + files:
                    path = owned_path(old_folder, *(Path(directory) / name).relative_to(old_folder).parts)
                    if name in files:
                        write_artifact_bytes(relocated(path), path.read_bytes())
        spans = self.spans(winner) + self.spans(loser)
        for span in spans:
            span["source_id"] = winner["id"]
        spans = list({json.dumps(s, sort_keys=True): s for s in spans}.values())
        if spans:
            folder.mkdir(parents=True, exist_ok=True)
            path = owned_path(folder, "spans.json")
            atomic_write_text(path, json.dumps(spans, ensure_ascii=False))
            connection.execute("UPDATE research_sources SET spans_path=? WHERE id=?", (str(path), winner["id"]))
        texts = [self.text(s) for s in (winner, loser)]
        text = texts[0]
        if texts[1] and texts[1] not in text:
            text = "\n\n".join(filter(None, (text, texts[1])))
        if text:
            path = owned_path(self.scratch(winner["task_id"]), winner["id"] + ".txt")
            atomic_write_text(path, text)
            connection.execute("UPDATE research_sources SET text_path=?,chars=?,status='read' WHERE id=?",
                               (str(path), len(text), winner["id"]))
        for asset in connection.execute("SELECT id,image_path FROM research_assets WHERE source_id=?", (loser["id"],)).fetchall():
            connection.execute("UPDATE research_assets SET image_path=? WHERE id=?",
                               (relocated(asset["image_path"]), asset["id"]))
        rank = {"abstract_only": 0, "excerpt": 1, "partial": 2, "full_text": 3}
        richer = max((winner, loser), key=lambda s: (rank[s["content_status"]], s["chars"]))
        columns = ("content_status", "acquisition", "processing", "revision", "kind", "title", "fetched_at", "error")
        connection.execute("UPDATE research_sources SET " + ",".join(c + "=?" for c in columns) +
            ",coverage_json=?,pdf_url=COALESCE(?,pdf_url),links_json=?,pdf_attempts_json=? WHERE id=?",
            (*(richer[c] for c in columns), json.dumps(richer["coverage"]), richer["pdf_url"],
             json.dumps(list(dict.fromkeys(winner["links"] + loser["links"]))),
             json.dumps(list(dict.fromkeys(winner["pdf_attempts"] + loser["pdf_attempts"]))), winner["id"]))
        # Resume optional vision from both manifests using the original revision
        # and asset IDs, even when the label winner was only an abstract.
        manifests = []
        for item in (winner, loser):
            path = owned_path(self.source_folder(item), "parsed.json")
            if path.is_file():
                manifest = json.loads(path.read_text(encoding="utf-8"))
                for figure in manifest.get("figures") or []:
                    figure["_research_revision"] = figure.get("_research_revision") or item["revision"]
                    if item is loser:
                        figure["image_path"] = relocated(figure.get("image_path"))
                manifests.append((item, manifest))
        if manifests:
            manifest = next((m for s, m in manifests if s is richer), manifests[0][1]).copy()
            manifest["figures"] = [f for _, m in manifests for f in m.get("figures") or []]
            atomic_write_text(owned_path(folder, "parsed.json"), json.dumps(manifest, ensure_ascii=False))
        if richer is loser:
            download = owned_path(old_folder, "download.pdf")
            if download.is_file():
                write_artifact_bytes(owned_path(folder, "download.pdf"), download.read_bytes())

    def run_folder(self, task_id):
        """The run directory, shared with reports and exports this feature keeps."""
        if self.get(task_id) is None:
            raise ValueError("unknown research task")
        return task_path(self.root, task_id)

    def scratch(self, task_id):
        """Caches owned by full-text reading; everything here is discarded on cleanup."""
        if self.get(task_id) is None:
            raise ValueError("unknown research task")
        return cache_path(self.root, task_id)

    def source_folder(self, source):
        return owned_path(self.scratch(source["task_id"]), source["id"])

    def attempt_pdf_candidate(self, source_id, url):
        """Persist before dispatch, including failed/unknown acquisitions."""
        with connect(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            attempts = json.loads(connection.execute("SELECT pdf_attempts_json FROM research_sources WHERE id=?",
                                                     (source_id,)).fetchone()[0])
            if url in attempts:
                return False
            connection.execute("UPDATE research_sources SET pdf_attempts_json=? WHERE id=?",
                               (json.dumps([*attempts, url]), source_id))
            return True

    def content_metadata(self, source_id, *, content_status, acquisition, coverage=None, processing="complete", revision=None):
        if content_status not in {"abstract_only", "partial", "full_text", "excerpt"}:
            raise ValueError("invalid content status")
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_sources SET content_status=?,acquisition=?,coverage_json=?,processing=?,"
                "revision=COALESCE(?,revision) WHERE id=?", (content_status, acquisition, json.dumps(coverage or {}),
                processing, revision, source_id))

    def save_spans(self, source, spans):
        folder = self.source_folder(source)
        folder.mkdir(parents=True, exist_ok=True)
        path = owned_path(folder, "spans.json")
        atomic_write_text(path, json.dumps(spans, ensure_ascii=False))
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_sources SET spans_path=? WHERE id=?", (str(path), source["id"]))

    def spans(self, source):
        if not source.get("spans_path"):
            return []
        path = owned_path(self.source_folder(source), "spans.json")
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []

    def add_asset(self, source, revision, figure):
        from app.services.research import _decode
        path = figure.get("image_path")
        image_hash = None
        if path:
            path = Path(path)
            folder = self.source_folder(source)
            path.relative_to(folder)
            # Validate every component, including parser-selected filenames.
            path = owned_path(folder, *path.relative_to(folder).parts)
            if not path.is_file():
                path = None
            else:
                image_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        identity = json.dumps([source["id"], revision, figure.get("page_number"), figure.get("bbox"),
                               figure.get("caption"), image_hash], sort_keys=True)
        asset_id = hashlib.sha256(identity.encode()).hexdigest()
        with connect(self.db_path) as connection:
            existing = connection.execute("SELECT * FROM research_assets WHERE source_id=? AND revision=? "
                "AND image_path IS ? AND page IS ? AND caption IS ? AND image_hash IS ?",
                (source["id"], revision, str(path) if path else None, figure.get("page_number"),
                 figure.get("caption"), image_hash)).fetchone()
            if existing:
                return _decode(existing)
            connection.execute("INSERT OR IGNORE INTO research_assets "
                "(id,task_id,source_id,revision,page,caption,image_path,metadata_json,image_hash) VALUES (?,?,?,?,?,?,?,?,?)",
                (asset_id, source["task_id"], source["id"], revision, figure.get("page_number"), figure.get("caption"),
                 str(path) if path else None, json.dumps(figure.get("metadata") or {}), image_hash))
            return _decode(connection.execute("SELECT * FROM research_assets WHERE id=?", (asset_id,)).fetchone())

    def assets(self, task_id, source_id=None):
        from app.services.research import _decode
        with connect(self.db_path) as connection:
            return [_decode(row) for row in connection.execute("SELECT * FROM research_assets WHERE task_id=?" +
                (" AND source_id=?" if source_id else "") + " ORDER BY id",
                (task_id, source_id) if source_id else (task_id,))]

    def reserve_asset(self, task_id, asset_id, model):
        """Consume before dispatch. Unknown outcomes are charged forever for this asset."""
        with connect(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            run = connection.execute("SELECT depth,budget_json FROM research_runs WHERE task_id=?", (task_id,)).fetchone()
            budget = {**FIGURE_DEFAULTS, **json.loads(run["budget_json"])}
            asset = connection.execute("SELECT * FROM research_assets WHERE task_id=? AND id=?", (task_id, asset_id)).fetchone()
            if not asset or connection.execute("SELECT 1 FROM research_dispatches WHERE asset_id=?", (asset_id,)).fetchone():
                return False
            rows = connection.execute("SELECT source_id FROM research_dispatches WHERE task_id=?", (task_id,)).fetchall()
            papers = {r[0] for r in rows}
            if (len(rows) >= budget["figure_calls"] or
                    sum(r[0] == asset["source_id"] for r in rows) >= budget["figure_calls_per_paper"] or
                    asset["source_id"] not in papers and len(papers) >= budget["figure_papers"]):
                return False
            connection.execute("INSERT INTO research_dispatches(asset_id,task_id,source_id,model) VALUES (?,?,?,?)",
                               (asset_id, task_id, asset["source_id"], model))
            connection.execute("UPDATE research_assets SET state='reserved' WHERE id=?", (asset_id,))
            return True

    def complete_asset(self, asset_id, description, metadata):
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_assets SET state='complete',description=?,metadata_json=? WHERE id=?",
                               (description, json.dumps(metadata), asset_id))
            connection.execute("UPDATE research_dispatches SET state='complete' WHERE asset_id=?", (asset_id,))

    def recrop_path(self, task_id, asset_id):
        """Where a figure re-cropped from its page is written (inside its source's scratch folder)."""
        asset = next(a for a in self.assets(task_id) if a["id"] == asset_id)
        folder = owned_path(self.source_folder(self.get_source(asset["source_id"])), "recrops")
        folder.mkdir(parents=True, exist_ok=True)
        return owned_path(folder, asset_id + ".png")

    def replace_asset_image(self, task_id, asset_id, path, *, width=None, height=None):
        """Use a re-cropped picture for this figure (same caption and page, the whole figure)."""
        asset = next(a for a in self.assets(task_id) if a["id"] == asset_id)
        folder = self.source_folder(self.get_source(asset["source_id"]))
        path = owned_path(folder, *Path(path).relative_to(folder).parts)
        metadata = {**asset["metadata"], "recropped": True, "parser_image_hash": asset.get("image_hash")}
        if width and height:
            metadata.update(width=width, height=height)
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_assets SET image_path=?,image_hash=?,metadata_json=? WHERE id=?",
                               (str(path), hashlib.sha256(path.read_bytes()).hexdigest(), json.dumps(metadata), asset_id))
        return next(a for a in self.assets(task_id) if a["id"] == asset_id)

    def promote_asset(self, task_id, asset_id):
        """Journal destination before the atomic copy; replay either side of a crash."""
        asset = next(a for a in self.assets(task_id) if a["id"] == asset_id)
        if not asset["image_path"] or not asset["image_hash"]:
            return None
        folder = owned_path(self.root.parent, "research_kept", task_id)
        folder.mkdir(parents=True, exist_ok=True)
        suffix = Path(asset["image_path"]).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            return None
        target = owned_path(folder, asset_id + suffix)
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_assets SET promotion_state='pending',retained_path=? WHERE id=?",
                               (str(target), asset_id))
        if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != asset["image_hash"]:
            source = self.get_source(asset["source_id"])
            source_folder = self.source_folder(source)
            original = Path(asset["image_path"])
            original = owned_path(source_folder, *original.relative_to(source_folder).parts)
            temporary = owned_path(folder, asset_id + ".tmp")
            shutil.copyfile(original, temporary)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != asset["image_hash"]:
                temporary.unlink()
                raise ValueError("research image changed")
            os.replace(temporary, target)
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_assets SET promotion_state='complete' WHERE id=?", (asset_id,))
        return target

    def finalise(self, task_id):
        """Caller holds the writer lease; only terminal runs may discard scratch."""
        from app.services.tasks import TaskStore
        task = TaskStore(self.db_path).get(task_id)
        if not task or task.status not in {"done", "failed", "cancelled"}:
            return False
        run = self.get(task_id)
        if run is None:
            return False
        if run["cleanup_completed"]:
            return True
        # The deterministic interim writer selects all cards; failed/cancelled
        # runs have no report selection. Keep only images the saved report links.
        reports = [e["payload"] for e in TaskStore(self.db_path).events(task_id, limit=None)
                   if e["kind"] == "answer" and "ask_seq" not in e["payload"]]
        text = reports[-1].get("text", "") if reports else ""
        selected = set(re.findall(r"!\[[^\]]*\]\(/research/" + re.escape(task_id) + r"/assets/([a-f0-9]{64})\)", text))
        for asset in self.assets(task_id):
            if asset["id"] in selected and asset["promotion_state"] == "pending":
                if self.promote_asset(task_id, asset["id"]) is None:
                    return False  # Leave the journal and original image for replay.
            elif asset["id"] not in selected and asset["retained_path"]:
                folder = owned_path(self.root.parent, "research_kept", task_id)
                path = owned_path(folder, Path(asset["retained_path"]).name)
                path.unlink(missing_ok=True)
                with connect(self.db_path) as connection:
                    connection.execute("UPDATE research_assets SET retained_path=NULL,promotion_state='none' WHERE id=?", (asset["id"],))
            # Parser metadata may contain full page OCR or context. Terminal
            # retention keeps identity/quality, plus evidence quotes in cards.
            metadata = {key: value for key, value in asset["metadata"].items() if key in {
                "quality_status", "quality_reasons", "asset_kind", "is_content", "is_complete", "figure_type",
                "vision_provider", "vision_model", "image_hash", "width", "height", "bbox", "asset_type"}}
            with connect(self.db_path) as connection:
                connection.execute("UPDATE research_assets SET metadata_json=? WHERE id=?", (json.dumps(metadata), asset["id"]))
        self.remove_legacy_text(task_id)
        remove_scratch(self.root, task_id)
        with connect(self.db_path) as connection:
            connection.execute("UPDATE research_sources SET text_path=NULL,spans_path=NULL WHERE task_id=?", (task_id,))
            connection.execute("UPDATE research_assets SET image_path=NULL,description=NULL WHERE task_id=?", (task_id,))
            # Commit only after every promotion, deletion and checkpoint cleanup
            # succeeds. A crash before this commit leaves the run retryable.
            connection.execute("UPDATE research_runs SET cleanup_completed=1 WHERE task_id=?", (task_id,))
        return True

    def sweep_terminal(self, exclude=()):
        with connect(self.db_path) as connection:
            pending = [row[0] for row in connection.execute(
                "SELECT r.task_id FROM research_runs r JOIN tasks t ON t.id=r.task_id "
                "WHERE r.cleanup_completed=0 AND t.kind='research' "
                "AND t.status IN ('done','failed','cancelled')")]
        for task_id in pending:
            if task_id in exclude:
                continue
            try:
                with workspace_lease(self.root, task_id) as descriptor:
                    if descriptor is not None:
                        self.finalise(task_id)
            except Exception:
                # Leave the receipt incomplete for retry; one damaged cache must
                # not block cleanup of other runs or the worker's scheduler.
                logger.exception("research_cleanup_failed task_id=%s", task_id)
