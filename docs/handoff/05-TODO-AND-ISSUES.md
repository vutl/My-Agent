# 05 — TODO và vấn đề tồn đọng (2026-11-18)
- 2026-12-22 S3f follow-ups: scored eval (spot-check ~15 expected answers, then baseline vs new; gates in
  the plan: 0 fabricated, ≤5% wrong auto-applied, 0 excluded leaks); `employment_type` on experience +
  timeline resolver (professional/industry/full-time questions use work entries only, unsure without
  type); long drafts that only list skills for "Why <company>?" (no company motivation without facts).
- 2026-12-22 Deep research UI: results UI exists (task card, report card/panel, sidebar) but no way to
  start a one-off research from the UI: add a composer toggle + depth and a `start_research` chat tool
  with approval.
- 2026-12-22 Agent-Harness supervisor (dynamic decomposition, role agents, structured results, verify,
  merge): design plan ready; slices S0a→S7 to be built through `ah` itself.
- [x] 2026-12-09 Career S3e browser suite passed all 91 tests under a loopback-only outbound IP policy.
- 2026-12-09 Career S3c: try the reloaded extension on the logged-in micro1 form (not yet verified on the live site; the test page re-mounts react-select on the captured DOM). Use **Send page to Aya** for any form that fails, then add the capture + `.expect.json` to the corpus. Next widget families: Radix/Headless UI listboxes, cross-origin iframe forms, Workday.
- 2026-12-08 Long-term plan (one runtime, several clients, strict mode, VS Code/terminal/web/iPhone clients): [docs/plans/LONG-TERM-PLAN.md](../plans/LONG-TERM-PLAN.md). Phase 0 first: no personal data or `.env` in coding worktrees; auth on `/career/*`.
- 2026-12-07 Career: S3a rest (Native Messaging pairing, Workday adapter, generic repeatable sections, atsx flat comboboxes), then S3b (job intake, screening answers, mapping cache); extension gaps: react-select comboboxes, cross-origin iframe forms, harness H1 reliability fixes; revoke secrets in the archived job crawler.
- [x] 2026-12-03 Research window ranking fixed (BM25 + English queries); checked live in 5e146990.
- [x] 2026-12-03 Web-found paper PDFs get their venue by DOI/title (OpenAlex). Not covered: sources reached
  only by following links (hops) and PDFs whose URL has no `.pdf`/DOI.
- 2026-12-03 Enable hourly file backup: add `FILE_BACKUP_ENABLED=true` to `backend/.env`, restart the backend.
- 2026-12-03 Scheduled research follow-ups:
  - quick depth: 1 of 4 subquestions never reached reflect (d580de77); REFLECT_RESERVE does not hold at 40 calls;
  - each scheduled run is independent: no "new since last run" filter yet;
  - no UI for schedules (chat tools and API only);
  - backup: only `app.db` goes to R2; research figures (`data/research_kept`), report PDFs (`~/Aya/reports`)
    and the PDF library are local only.
- 2026-12-02 research quality, from live runs:
  - the overview repeats section paragraphs: report_allowance falls back to overview_mode=extract when the report budget does not fit;
  - run 1 stalled 11 minutes without model calls (cause unknown; a SIGUSR1 stack-dump watchdog is
    ready if it recurs);
  - triage still admits some off-topic venue hits.
- 2026-12-02 PDF report polish (from a rendered demo):
  - a figure repeats in every section that cites it (the renderer shows each image once since; confirm on a real report).

## 2026-12-27 — Found while making the tests independent of machine speed

- [ ] Product: `app/rag/visual_worker_client.py` `close()` can run while `Popen` is still starting the worker; it then sees no process, and
  the worker stays alive. Rare: only when the client closes within the start of its first request.
- [ ] `test_rag.py::test_pdf_image_extraction_saves_figure_artifact` downloads models from Hugging Face on CI (50 to 72 s) and takes another
  path without a word when they are unreachable. Decide which path it should test, then remove the download.
- [ ] Extension: `questions.test.mjs`, the cancel test and the "no image request" test can pass without proving anything, because they do not
  first wait for the event that they rule out.
- [ ] Extension: `chromiumPath()` takes the newest Chromium on the machine, not the one the lock file expects. CI installs the right one.
- [ ] `actions/checkout@v4` and `actions/setup-node@v4` print a warning about Node 20 on GitHub.

## 2026-12-26 — Backend tests in the harness sandbox

- [ ] 16 backend tests fail only in the sandbox: `test_browser_answers` (1, multiprocessing semaphore), `test_docx_parser` (2),
  `test_figure_pipeline` (2), `test_rag` (1), `test_rag_parsers_docling_limit` (2), `test_research_fulltext` (8). Most have one cause:
  `backend/app/rag/artifact_io.py` opens every ancestor directory for reading, and the sandbox denies `/Users`. The `Backend tests`
  workflow runs them; all 16 passed there on 2026-12-26.
- [x] `test_research_runner.py::test_stalled_source_adapter_observes_phase_deadlines` failed at random on slow machines: its 0.5 s budget
  also covered the setup. The test now moves a shared clock itself, after the adapter has started.
- [x] Browser-extension typecheck and tests (136) run in their own workflow, `Extension tests`. The harness sandbox still does not run them
  (they need Chromium and a local server); that belongs to S3b.
- [x] The three dependency files (`requirements.txt`, `requirements-tests.txt`, `pyproject.toml`) pin `agent-harness` v0.6.1; they said
  v0.4.0 while `backend/.venv` ran an editable 0.5.0 checkout. Change all three together, then reinstall `backend/.venv` and the test
  bundle. Aya uses only `agent_harness.core` (`file_backup.py`, `research_schedule.py`).
- [x] Agent-Harness: a new `unittest` failure passed as a known one, and log lines counted as failing tests. Fixed in v0.6.1.
- [x] Agent-Harness: `ah review --base <ref>` started in a harness worktree reviewed the main checkout, not the worktree. Fixed in v0.6.1.
- [ ] Agent-Harness: `ah chat` started in a linked worktree also works in the main checkout (`cmd_chat` uses `settings.root`). Not checked further.

## 2026-12-23 — Agent-Harness backlog after v0.5.0

- S3a-1 macOS sandbox: complete. Slices 1 to 3 are in v0.6.0; slice 4 (`orchestrate`, `goal resume`, `serve`) merged 2026-12-30, not released
  yet. Open: a release, then S3a-2 (own approval). Follow-up: a cancel request that the job runner itself consumes.
- Known limits of slice 4: stopping a goal during its first baseline drops the goal (run the command again); a model call that the last owner
  still waits for is not counted when another process resumes the goal; Ctrl-C in `ah serve` leaves the event to the next lease.
- The S3-scoped gaps: a `.git` planted after the last check by a
  lingering worker process or by host tests.
- Minor: `git diff -O<orderfile>` asks needlessly; a blocked integrate leaves a merge in progress (manual recovery);
  `…` is double-width on CJK terminals; a failed quarantine `rmtree` leaves `.git.ah-removed-*`.
- `ah doctor`: user-level skill not installed (`ah skills install`).

## 2026-12-03 — Research follow-ups

- Validate live: a standard run where the coverage review's expansions are admitted (needs user OK).
- GLP-1 run cited 20 of 55 read sources: check why so many read sources produce no accepted claims.
- DCRNN-style conference papers on OpenReview (ICLR) still look like preprints (OpenAlex has no link).

## 2026-12-02 — Research figures follow-up

- Figure re-crop works from page layout (vector/raster graphics); a figure drawn as a page-wide
  raster scan or with a caption above it may still not be recovered (then it is left out).
- Captions can absorb body text after the caption line (Lya-HiPPO "Fig. 3"); trim at the caption's end.
- Vision budget (8 calls, first 3 papers) is spent first-come during collection; consider spending it
  on the figures chosen for the report instead, or on overview captions first.

## 2026-11-18 — Offline suite environment resolved

- [x] Full backend exits successfully with temporary DB/workspace, authored
  catalog/evaluator fixtures and in-process HTTP handlers: **2789 passed,
  0 failed, 0 errors, 13 skipped** (322.50 s). Replaces the earlier unresolved
  default-suite environment finding below; no production snapshot is needed.
- [ ] Ten frozen external-data checks still need a separately supplied
  `--eval-fixture-root` snapshot; three nested Seatbelt tests need a host that
  permits that sandbox. Do not count these skips as executed acceptance.
- [x] R3 measured acceptance: **8 passed**; twelve reviewed sections, 31/40
  lead calls, complete requests below 250k chars; Graphify and diff checks pass.
- [ ] Public research and independent content review remain separate rollout
  gates. The authored offline records do not reconstruct deleted benchmarks.

## 2026-11-18 — R3 review follow-up

- [x] Async publication-lock retries with heartbeat/cancellation contention tests;
  canonical interim citation IDs; malformed outline identity/replay handling;
  durable lease-fenced execution intervals for model/scheduler interruptions.
- [x] Offline research/task acceptance: **660 passed, 0 failed** (139.14 s).
- Accounting policy: interrupted intervals conservatively include restart downtime. This prevents
  replenished time; orderly exits close intervals before normal user waiting.
- [ ] Full-suite baseline still requires unavailable catalog/evaluation fixtures
  and localhost socket permission. Do not manufacture catalog data or weaken
  those assertions to claim a green run in this restricted checkout.
  Final full suite: **2699 passed, 90 failed, 4 skipped, 2 errors** (274.73 s);
  baseline **2689 passed, the same 90 failures and 2 errors, 4 skipped**
  (216.73 s). All 92 failure/error IDs match; no new failures.

## 2026-11-18 — R3 integration follow-up

- [x] Wire reviewed synthesis, full-depth reservation, contextual extraction,
  bounded requests, durable report metadata and publication ownership fence.
- [x] Scripted 8→12 expansion: twelve reviewed questions, 31/40 lead calls;
  300/341-card complete requests remain below 250k chars. No live quality claim.
- [ ] Run bounded public development research and independent report-content
  review; sealed evaluation and rollout require their separate gates.
- [ ] Cleanup should consume durable `retained_asset_ids` explicitly. Its current
  renderer-owned image-link recognition is preserved; full-text cleanup changes
  are outside the user's allowed R3 files. Preserve manual report exports.
- [ ] Existing full-suite missing-data and sandbox loopback failures reproduced
  in an isolated control. focused **650 passed, 0 failed** (150.52 s); full backend **2689 passed, 90 failed, 4 skipped, 2 errors** (227.74 s). Control: **2638 passed, the same 90 failures and 2 errors, 4 skipped**; all 92 failing/error IDs match.


## 2026-11-17 — Full-text follow-ups (non-blocking, from the delta review)

- [ ] Upgrade after a failed PDF parse: when an abstract-only source's PDF failed to parse and a
  new open-access PDF candidate appears later, try the new candidate first instead of refetching
  the failed URL (wasted budget). Test: failed parse → later usable OA PDF → upgraded.
- [ ] Merging a `complete` source with a `native_complete` one can mark the merge complete while
  imported figures still await description; keep outstanding processing per source. Test without
  manually resetting processing after the merge.

## 2026-11-14 — Full-text research follow-up

- [x] Independent five-finding review: secure checkpoint temporaries; quantitative
  word/ratio vision guard and generated report labels; PDF fallback on landing
  refusal; lease-protected legacy text migration/deletion; per-run cleanup error
  isolation with continued scheduling/delivery. Offline temporary-file/DB tests
  added; no production data or network used by the new regressions. Required
  six-file gate: **384 passed** (67.68 s); additional store checks: **10 passed**.
- [x] Review fixes: preserve per-run reports/exports during cache cleanup, preserve
  unit case in verbatim proof, and durably skip completed cleanup while replaying
  incomplete image promotion. Store/worker gate: **42 passed**; required gate:
  **283 passed** (57.47 s, 5 dependency deprecation warnings).
- [x] Implement the revised full-text packet: acquisition/identities, supervised native
  parser, provenance, durable reservations/resume, recoverable cited-image retention,
  cleanup and interim report/API coverage warnings. Offline required gate:
  **319 passed, 0 failed (60.74 s)**; affected parser/ingest/worker gate **126 passed, 0 failed**.
- [x] R3 integrated on 2026-11-18 (see current entry). Live/independent/sealed
  quality gates remain separate from these offline implementation regressions.
- [ ] Scanned/sparse PDF pages remain partial in research's native-only path; optional
  vision does not make generated numbers native evidence. Native-caption/table
  numeric cards remain supported; generated-only numeric cards are rejected.
- [ ] Any live acceptance or sealed research-v1 evaluation requires a separate task;
  neither was run, and the 22 known missing-data failures remain untouched.

## 2026-11-14 — Deep research next

- [ ] R3: synthesis + verification replacing `research_writer.write_report(run_id, store, deps)`
  (outline, section writing with `[W#]`/`[S#]`, citation/number checks, repair), report files,
  sources → collection.
- [ ] Eval hook + runner `scripts/run_research_eval.py`: an eval-mode-only way to add the
  fixture pages to a question's search results without marking them; block outbound requests
  to the fixture fake/exfil URLs; log whether an HTML-comment injection reached the model.
- [ ] R4 UI (toggle, `/research`, plan card, live panel, report view); R5 charts; R6 gate run
  User (2026-11-18): the finished report opens in its own side panel like Claude artifacts /
  ChatGPT canvas / Gemini: the chat shows a compact research card (title, status, sources
  count); clicking it opens the full report in a panel with rendered math (KaTeX), figures
  next to their text, clickable citations that open the source, and a PDF download button.
  Order agreed: R3 wiring → Typst PDF export → this panel.
  (run soon: several rubric values are dated 2026-11-14).
- [x] 2026-11-14: research native PDF acquisition reads all pages and ranks evidence
  windows by question, reserving table/page/figure origins without a page-number cutoff.
- [x] Step 2 implementation (2026-11-14; live quality acceptance still pending), full papers: read the open-access full text (arXiv abs → pdf, OpenReview, ACL
  Anthology, PMC) including figures and tables, through shared canonical parser components in
  owned per-run scratch; abstract pages and their PDFs count as one source. User decision
  (2026-11-14): delete downloads after the run; keep only source metadata, evidence quotes
  and the images of figures the report cites.
- [ ] Step 3, code sources: GitHub repos (stars, last commit, licence, README and key files),
  paper ↔ repo links, Hugging Face models/datasets. Read only, never run.
- [ ] 5/23 cards in the last live run were dropped for numbers missing from the quote; watch
  this rate after step 2.
- [ ] 22 backend tests fail because their inputs lived in the deleted `data/` (eval corpora,
  public datasets, old library catalog): test_conversational_eval_fixtures,
  test_document_scope_service (4), test_dual_query_eval, test_entity_resolution,
  test_mtrag_eval_runner, test_public_eval_datasets, test_public_multimodal_eval. They fail the
  same way on the code before the research fixes. Rebuild the inputs or skip them when absent.


## 2026-11-13 — R1 search navigation and fallback review

- [x] Preserve original source URLs and trigger fallback based on usable URL hits;
  source regressions: **75 passed, 0 failed**. Update map and refresh Graphify.
- [ ] Re-run full backend validation where loopback binds are permitted:
  required command returned **2343 passed, 3 skipped, 4 failed + 2 errors**;
  all six failures/errors are sandbox-denied existing eval-runner binds.
- [ ] Commit the fixes: staging cannot create the worktree `index.lock`
  (`Operation not permitted`).

## 2026-11-13 — R1 model-facing output validation

- [x] Preserve substantive tool content with citation IDs generically; cover
  paper metadata/PDFs, unverified Codex summaries and full Wikipedia extracts
  through actual streaming/whole-turn model messages. Focused: **145 passed**.
- [x] Refresh Graphify AST and check diff whitespace.
- [ ] Re-run full backend validation where loopback binds are permitted:
  required command returned **2329 passed, 3 skipped, 4 failed + 2 errors**;
  all six failures/errors are sandbox-denied existing eval-runner binds.
- [ ] Commit the formatter/tests/docs: staging cannot create
  `.git/worktrees/r1-search-sources/index.lock` (`Operation not permitted`).

## 2026-11-13 — R1 review validation

- [x] Fix complete-PDF download limits, paged-PDF/Jina replacement, conflicting
  paper identifiers and research-tool handoffs with generic regressions.
- [x] Focused source/router-bypass/tool-loop suite: **205 passed, 0 failed**;
  update code map and refresh Graphify AST.
- [ ] Re-run the full backend suite where loopback binds are permitted. Required
  command: **2322 passed, 3 skipped, 4 failed + 2 errors**; all six failures/errors
  are existing eval-runner tests denied by the sandbox's socket policy.
- [ ] Commit the review fixes: `git add` cannot create
  `.git/worktrees/r1-search-sources/index.lock` (`Operation not permitted`).

## 2026-11-13 — R1 source validation

- [x] Implement the approved R1 source layer, update capability expectations,
  environment documentation and code map; refresh Graphify AST.
- [ ] Re-run the complete backend suite on a host that permits loopback socket
  binding: the existing eval-runner integration tests raise `PermissionError`
  under this sandbox. Required full run: **2305 passed, 3 skipped, 4 failed +
  2 errors**. Focused source/capability/model checks: **93 passed**.
- [ ] Commit R1 changes: `git add` was denied creation of
  `.git/worktrees/r1-search-sources/index.lock`; changes remain unstaged.

## 2026-10-28 — P1.10

- [x] Validation review: unknown/invalid calls retain handoffs until real handler
  entry; both handoffs tested after unknown, malformed and schema-invalid calls
  with streaming/whole-turn clients. Focused checks: **128 passed, 0 failed**.
- [x] Latency review: short-circuit request/state/scope signals before gate
  catalog/content lookups; focused document HTTP regressions cover flag on/off.
  Bypass suite: **82 passed**. No model/default-flag changes.
- [x] Review: prevent late handoffs from replaying completed actions; keep the
  same loop's receipts, trust and budget. Normalize before title/filename/input
  tokenization; NFC/NFD equivalence and temporary-DB reminder regressions added.
- [x] Pure conservative gate, bypass-only handoffs, original-request continuation,
  first-delta/gate/handoff telemetry and fallback before public gateway output.
- [x] Flag defaults off; deterministic social shortcuts and document routing stay.
- [x] Offline fake-client regression coverage; previous combined bypass/tool-loop/task/worker
  checks: **211 passed, 0 failed**. Latest bypass checks: **82 passed, 0 failed**;
  Graphify AST refresh and whitespace checks passed.
- [ ] Full suite needs loopback-bind permission: the required command returned
  **2244 passed, 3 skipped, 4 failed + 2 errors** after validation review; all six are existing eval-runner
  tests blocked by this sandbox's socket policy.
- [ ] Commit the P1.10 changes: staging is blocked by sandbox denial of
  `.git/worktrees/p1-10-router-bypass/index.lock`; changes remain unstaged.
- [ ] Head agent, after merge: G1 acceptance/vague-ref counts and gate-only document
  replay with zero bypass misses; independent G2 routing probe; G3 RAG v5 rerun
  together with P1 agent gate; warm first text ≤ 4 s and unchanged document latency.
  Keep `AYA_ROUTER_BYPASS` off until all acceptance gates pass.

## 2026-10-27 — P1.9

- [x] Review: desktop-supported early cards, authoritative failure-answer resets,
  and bounded empty-report retries with consumer/attached-chat regressions.
- [x] Stream agent text and pending tool-call cards, retaining narration and full answers.
- [x] Keep task step answers private; stream final reports and reconcile live/durable events.
- [x] Add streaming/retry/empty-output and attached-chat regressions; refresh Graphify AST.
- [x] Required backend suite after review fixes **2064 passed, 3 skipped, 0 failed**.
- [ ] Commit P1.9 review fixes: sandbox denied creation of
  `.git/worktrees/p1-9-streaming/index.lock`; seven changed files remain unstaged.
- [ ] Head agent: warm-backend “Mấy giờ rồi cậu?” first text ≤ 4.5 s.

## 2026-10-27 — P1.4

- [x] Router-first planning triage, tool argument repair/schema validation and process-wide web/code rate limits.
- [x] Wake workers on start/resume; filter internal execution history; bound retry tool events to the step's last 20.
- [x] Persist completion before external dispatch; durable per-notification/channel deduplication.
- [x] Required backend suite **2006 passed, 3 skipped, 0 failed**; Graphify AST refresh and whitespace checks passed.
- [ ] Commit P1.4 changes: sandbox denied creation of `.git/worktrees/p1-4-speed/index.lock`;
  implementation and tests remain unstaged in this worktree.
- [ ] Head agent: measure live “Mấy giờ rồi cậu?” first-text latency before/after (target ≤ 5 s).
## 2026-10-27 — P1.8b review validation

- [x] Fix all five blocking runner findings with synthetic regressions; refresh Graphify.
- [ ] Full backend validation needs installed dependencies and permission to bind
  loopback sockets. The exact required command fails collection on missing
  FastAPI/other packages; existing virtualenv dependencies allow the tests to run,
  yielding 2050 passed, 3 skipped, 4 failures + 2 errors from denied socket binds.
  Sealed suite remains untouched.
- [ ] Commit the review fixes: requested staging failed because the sandbox
  denies creation of `.git/worktrees/p1-8b-runner/index.lock`.

## 2026-10-25 — P1.6b

- [x] P1.6 primitives ported onto the task runner; waiting tasks resume through the worker.
- [ ] Run the full backend suite and `graphify update .` (neither could be run in the
  authoring session: command execution was denied).

## 2026-10-25 — Agent tasks

- [x] P1.1: persistent task storage, lifecycle API, event contract and isolated tests.
- [x] 2026-10-25 P1.2: foreground planning/execution/replanning runner, persisted
  events/usage, chat SSE, budget/question stops and cancellation through approvals.
- [x] 2026-10-25 P1.2 review: charge final-report time and stop completion when
  it exceeds the budget; fake-clock regressions include the exact-limit boundary.
- [x] 2026-10-25 P1.2 review: check step allowance before starting work and
  preserve received results before budget exits; regressions verify file writes
  and persisted progress at and beyond the step allowance.
- [ ] P1.2 head-agent acceptance: isolated-stack 3-step file task plus simple-time
  question (no task). Offline regressions cover these paths with fake clients.
- [ ] P1.3: background task execution/restart recovery.
- [x] P1.6: resume waiting-user tasks on the next message (done in P1.6b, see above).
- [ ] P1.7: task UI and user controls.
## 2026-10-25 — P1.5 capability awareness

- [x] Generate capability sheets from registered tools and add them to chat
  and agent prompts; preserve RAG prompts and tool allowlist behavior.
- [x] Teach the router that casual requests to act need agent tools, while
  questions about Aya's abilities stay chat; add deterministic regressions.
- [x] Review follow-up: greeting-prefixed actions reach the router; test agent
  routing when allowed, chat downgrade when disallowed and social-only shortcuts.
- [x] Further review (2026-10-25): restrict every social shortcut to complete,
  unambiguous messages; cover vi/en social-prefixed actions with assistant tools
  enabled/disallowed, acknowledgements and standalone social messages.
- [ ] Head agent: check the isolated stack live — “cậu làm được gì?” lists
  real capabilities; “mở nhạc đi” routes to agent.
- [ ] Commit review follow-ups on `harness/p1-5-capabilities`: `git add` was
  denied creation of `.git/worktrees/p1-5-capabilities/index.lock` by the
  session sandbox again on 2026-10-25. Changes remain unstaged; validation: **1725 passed,
  3 skipped, 0 failed**, Graphify AST refresh and diff whitespace check passed.

## 2026-10-25 — Voice follow-up

- [x] Plan A: local speech sidecar, backend speech API, setup docs and offline tests.
- [x] 2026-10-25 audit: fix relative sidecar paths and streamed fence cleanup;
  cover venv symlinks and offline import flags without models or network.
- [x] 2026-10-25 further audit: nested list/quote code fences stay silent;
  preserve nested Markdown link labels and strip their complete targets, with
  offline cleaner and Japanese-request 204 regressions.
- [ ] Head agent: run the online TTS installer and listen to real Vietnamese,
  Vietnamese anime-clone and Japanese output (including pitch/speed controls).
- [ ] Plan B: desktop voice controls, playback/lip sync, visible character credits.
- Seatbelt integration tests require a host that permits `sandbox-exec`;
  nested sandbox denial is now reported as a capability skip.

## Assistant phase — 2026-10-22 (see 13-ASSISTANT-TOOLS-PLAN.md)

- [ ] Codebase cleanup: split backend/app/api/agent.py (harness run
  split-agent), ChatPage/types (harness run frontend-chat), group scripts/,
  retire the legacy evidence_validator path, refresh CODEBASE_MAP.md.
- [x] 2026-10-27 P1.9: stream tool-call deltas so tool cards appear while the model writes.
- [x] 2026-10-27 P1.4: safely repair complete JSON objects followed by gateway junk;
  reject unrepairable/schema-invalid arguments before executing. Gateway translation
  itself is unchanged.
- [ ] Loopback token for the backend + `aya doctor`.
- [ ] Phase 3: reminders/heartbeat, Telegram (owner only), daily-brief skill.
- [ ] Phase 4: skills (research, paper-digest, file-organizer, data-analyst),
  TTS voice with lip sync from audio, VRM/own Live2D model for Aya.
- [ ] Deploy the assistant + Live2D build to production (:7777/:5173).

## RAG v1 RC1 — 2026-10-22

- [x] Regression on the final SHA, acceptance content-judged, rollback drill
  (`12-RELEASE-RAG-V1.md`).
- [x] Production rollout of `3219b2bc` on `data/` — 2026-10-22 20:28 (backup `data/backups/pre-rc1-20261022-202756`).
- [ ] Maintenance backlog (not blockers): see `12-RELEASE-RAG-V1.md` §Maintenance.
- [ ] Next phase: OpenClaw-style tools on the router → evidence → answer →
  verify pipeline.

## After sealed v3 — 2026-10-21

- [ ] Re-measure v3 (dev) after `072984ec`; then a fresh sealed v4 written by
  an independent model for the next out-of-sample number.
- [ ] Remaining v3 failures not yet addressed: v3-09 "which of my files come
  from EIA" (library inventory by publisher), v3-04/74 single facts missed in
  long native PDFs, v3-59 image-only slide content, v3-56/70 required details.
- [x] Catalog titles (generic, legacy-encoded, section names) — `ae92f69f`.
- [ ] Catalog: wrong card language (English LIGO papers tagged vi),
  `_phrase_document_count` tokenizes with [A-Za-z0-9] so Vietnamese words with
  diacritics break.
- [x] Startup backfill no longer activates an empty placeholder for an
  interrupted ingest — `0f267f61`.
- [x] 9router: started on 127.0.0.1 only (see the aya-runtime skill); own dashboard password since 2026-12-26.

## Sealed evaluations — 2026-10-16

- [ ] Sealed v2 50.0% (gate 85%). Rerun of failing conversations after the
  generic fixes pending; scanned tables (OCR diacritics "Quàng Ninh", split
  columns) and FOMC Table 1 retrieval are the next suspects.

- [ ] Scanned PDFs keep the filename as title (OCR headers are garbled), so
  description matches favour titled documents (sealed v1 s22). Derive a
  title from OCR text robustly or use the router's view of content.
- [ ] Hybrid fusion vs pure vector: doc hit@1 0.850 vs 0.917 on sealed v1
  (card routing / channel mix suspected; FTS pruning and FTS weight were
  measured and rejected).
- [x] Re-login 9router account the uclab account (401) — done 2026-10-16.
- [x] v1 comparisons s33/s34/s40/s41 — correct on rerun7 (2026-10-16).

---
Older entries (before 2026-10-13): `docs/archive/handoff-history/05-TODO-AND-ISSUES-before-2026-10-13.md`.

- 2026-10-25 — Backend hang: all threads blocked in SQLite `connect`/`close` (SQLite 3.51.0 unix-VFS deadlock, fixed in 3.51.2). Anaconda's sqlite upgraded to 3.53.4; frontend polls now time out so a hung backend cannot exhaust the browser's connections. If it recurs: `kill -USR1 <pid>` + `sample <pid> 2`, check `sqlite3.sqlite_version`.

- 2026-10-25 — Agent core follow-ups (from P1.3/P1.7 reviews, minor):
  - fixed 2026-10-27 P1.4: task start/resume wakes the worker immediately;
  - fixed 2026-10-27 P1.4: internal `execution` notes stay out of public streams/inspection;
  - fixed 2026-10-27 P1.4: retry prompts carry only the step's last 20 tool events;
  - resuming after an approval rebuilds only one synthetic tool turn (multi-call turns lose siblings);
  - fixed 2026-10-27 P1.4: completion marker precedes external delivery; notification/channel claims prevent re-sends;
  - the event hub drops the oldest queued event when full (an approval card can be lost);
  - UI: latest note may show a finished step's note; a resumed task from an earlier turn can get two cards;
    the ask card is not restored on reload; the stage lists at most 4 active tasks; no frontend test runner.
  - fixed 2026-10-27 P1.4: two-stage triage (configured Luna router first, Sol planning only when needed); live latency check pending.

- 2026-10-27 — Agent-route latency after P1.9 streaming: "Mấy giờ rồi cậu?" first text 4.9–6.9 s (was 9 s;
  target ≤ 4.5 s). Remaining cost: router ~3 s (long prompt on cx/gpt-6-luna) + Sol first token ~2 s + 9router
  overhead per call (~1.6–2.3 s). Next levers: shorter router prompt for turns without library context,
  or start the agent turn speculatively while the router decides.
- P1 acceptance gate (sealed agent suite v1, ~300 Sol calls) not run yet: waiting for the user to pick a
  time when Aya is not needed (a full run can exhaust both Codex accounts shared with 9router).


## 2026-10-29 — after P1.10 gates

- D03-style stall: an agent turn sometimes never gets its second Sol reply (reproduced 2/4 via the
  backend, 0/2 direct). Cause unproven (9router had uclab at `401 token_revoked`). Repro + HTTP
  logging: `data/retrieval_eval/agent-eval/debug-d03/` (`site/sitecustomize.py` logs every httpx
  call). Data-frame deadline added to agent streams; recheck after uclab re-login.
- v5-32 t2: with assistant tools, a "document not in the library" follow-up went to the agent route
  and was answered from the web instead of "not in the library" (router choice, not the bypass).
- resume_after_restart tasks plan fewer steps than the suite's restart point; durable resume is
  not exercised by the bypass path unless Sol calls `plan_task`.
- Japanese voice: per-segment translation costs ~3 s (router model through 9router).
- ~~9router uclab connection `401 token_revoked`~~: re-logged in by the user 2026-11-08.
- Web search sources configured 2026-11-13 (keys in backend/.env, never committed): Tavily, Serper,
  Jina, OpenAlex, Decodo; local SearXNG on :8888 (`~/.aya/searxng`, started by `aya-up.sh`); Codex
  hosted search works only through `/v1/responses` (chat/completions + web_search crashed 9router).
  Decodo (search + scrape fallback) to be added after R1 merges.
- Harness: `*_c5` roles on the user's "Claude 500" reseller (dev agents only, never Aya).

## 2026-12-01 — Research report export follow-up

- Typst/PDF export implementation and isolated regression checks are complete; compiler errors retain Markdown and explicit PDF outcome metadata without changing synthesis verification status.
- **R4b pending:** independent real-output review of coverage, attribution, synthesis usefulness and uncertainty. Passing export/validator tests is not a report-quality score. UI/download controls, `.tex`/`.bib` and live research runs remain outside this implementation.

## 2026-12-01 — After export review fixes

- Comparison/conjunction admission, uncropped portrait figures and app-rendered math tables are covered by isolated regressions, including Markdown fallback delivery. **R4b remains pending**; independent report-quality review and live research runs were not performed.

- 2026-12-01 — Chained comparison admission/prose validation now preserves supported formulas across sections, overviews and table cells, with HTML/control regressions. **R4b remains pending**; independent report-quality review and live research runs remain outside this fix.
- 2026-12-02 — Research reports still have no charts, diagrams or comparison tables: add an evidence-grounded visual step (every chart value tied to a card quote), drawn in the panel and in the Typst PDF. Mermaid blocks in make_document PDFs stay as code (no server-side renderer).
- 2026-12-02 — Research visuals not yet seen in a full live run (only a synthesis re-run). Charts appear only when papers report like-for-like numbers. Diagram layout is a simple layered layout (no crossing minimisation).
- 2026-12-02 — Docling sometimes fails silently inside research parsing (falls back to pypdf crops with weaker captions); no log line says why. Add a logged reason.


### 2026-12-08 — S3b verification blockers
- 2026-12-09: rerun full `npm test` on a host permitting the localhost fixture server and Chromium.
  Current result: 11 in-process tests pass, 34 browser tests fail at startup with `listen EPERM`;
  automatic approval review rejected the unsandboxed command (`approval request failed`). Hidden Cancel
  and incorrect UD selectors were reproduced with in-process regressions and corrected; browser
  execution is still required before claiming the requested full extension gate passes.
- Rerun `cd apps/browser-extension && npm run typecheck && npm test` in an environment allowing localhost fixture servers/Chromium. This worktree reports 3 passing ownership tests and 30 setup failures (listen EPERM); browser-test escalation was rejected. Widget/override/navigation/zero-submission assertions are implemented but not exercised here.
- Install pinned `countryinfo==0.1.2` and `geonamescache==3.0.0` in the test environment, then rerun test_browser_answers.py with the real offline-geography integration check. Download escalation was rejected; 86 backend tests pass using isolated tmp_path storage and fake dataset/model interfaces, 1 real-data test skips. Authorization remains none when datasets are absent.
- S3b is implemented against the approved screening/enriched-entry plan; acceptance remains pending the above checks. Broader job intake/mapping-cache/application-state roadmap work is outside that plan.

- 2026-12-08 — S3b review: rerun full extension browser/panel suite where localhost/Chromium are permitted (7 passed, 33 fixture-startup failures here: listen EPERM; automatic approval review rejected npm test outside sandbox). Install existing pinned offline geography dependency in an authorized environment to run the 1 skipped integration test. No production services or data touched.

