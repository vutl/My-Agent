# 04 — Already done (updated 2026-12-30)
- 2026-12-30 — Agent-Harness S3a-1 slice 4 merged (AH PR #13): `ah orchestrate`, `ah goal resume` and `ah serve` test in the sandbox; AH's own suite runs in the sandbox on CI.
- 2026-12-30 — Visual worker: waits for the exit code of a worker that died, so the retry on the CPU always happens (PR #7, three regression tests).
- 2026-12-27 — Extension tests on CI (PR #2); two clock-dependent backend tests fixed (PR #3, #5); Aya on agent-harness v0.6.1 everywhere (PR #4).
- 2026-12-27 — Time limits in 25 test files no longer depend on the speed of the machine; a new check refuses short ones.
- 2026-12-26 — Agent-Harness v0.6.1 released and installed (PR #10, #11, #12): a new test failure no longer passes as a known one; `ah review` reads the worktree it is started in.
- 2026-12-26 — Backend suite runs in the harness sandbox (dependency bundle); PDF report status label localised, stray space after display math removed; swallowed research errors logged.
- 2026-12-25 — Agent-Harness v0.6.0 released and installed (PR #8, #9): sandboxed tests in `ah do` are now on this machine. Obsidian vault refreshed.
- 2026-12-25 — Agent-Harness S3a-1 slice 3 merged (PR #7): `ah do` and `harness_do` run tests in the macOS sandbox, with quarantine, cancel, audit and redaction.
- 2026-12-25 — Agent-Harness S3a-1 slices 1 and 2 merged (PR #5, #6): sandboxed test runner core and test policy, not yet used by any command.
- 2026-12-22 — Career S3f merged (reasoning answers for choice and text questions, drafts as suggestions, server-side answered filter); live-checked on a Greenhouse form without submitting. Agent-Harness bash policy fixed (e970f0c, per-command parse, argument/path guards, red-team regressions).
- 2026-12-15 — CV renderer: standard resume structure (Summary, Education, Technical Skills, Experience, Research Experience, Projects with repo links, one-line Publications and Certifications). Master CV re-rendered from the user's AI Engineer wording; 2 pages, nothing trimmed.
- 2026-12-09 — S3d merged (City filled after State on live micro1); S3e sourced guesses applied immediately, confirm only saves.
- 2026-12-09 — Career S3e adds ordered option matching, ranked reuse of confirmed answers, and model
  guesses with validated evidence indices. Saved or profile evidence is displayed before confirmation.
- 2026-12-09 — Career S3c accepted and merged (0e98f99): generic question text (preceding label blocks, numbering stripped), ARIA + react-select comboboxes, text/number questions, one-click Fill (no Scan), ask-once answers saved per question, availability rule from study_mode, paired `POST /browser/snapshot` into data/career/form-corpus, cleaner panel. Real micro1 DOM fixture + real react-select with the page's own options; extension **85/85**, backend **3261 passed / 10 skipped**; Codex review approve; semi-live run with the real backend (:7777) on the micro1 DOM: 8/8 questions found, Q2 = Yes (availability), 7 personal facts under Needs you.
- 2026-12-09 S3b follow-up: completed exact UD selectors/fixture and ordered language candidates;
  moved Cancel outside section progress so delayed answer requests remain cancellable. New unit
  regressions failed before the fixes and pass afterward. Backend 15 + 92 passed, 1 geography skip;
  extension typecheck/build and 11 in-process tests pass. Full browser acceptance remains blocked by
  localhost EPERM and rejected escalation. No commits or `data/` reads.
- 2026-12-07 Career Agent S3a fixes from the first live TikTok run: pickers without Present (expected graduation, never guessed), stuck dropdowns, resume upload under a class-titled block, single-run panel, re-injection after extension reload.
- 2026-12-07 Career Agent S3a (part 1): repeatable sections on TikTok Careers (add, fill, confirm-to-replace, confirm-to-remove), combobox and month-picker handlers.
- 2026-12-07 Career Agent S2: Chrome extension that fills application forms from the profile and uploads the tailored CV (no model calls, never submits).
- 2026-12-07 Career Agent Phase 0 plan (docs/career/) and S1: career profile, Typst master CV, job-tailored CV (API + chat tool).
- 2026-12-03 Web-found paper PDFs get their venue from OpenAlex (DOI in URL or exact title) before triage.
- 2026-12-03 Live standard run 5e146990 checked; worker steps retry malformed JSON once; more publisher hosts count as peer-reviewed.
- 2026-12-03 Research window ranking: BM25 over subquestion + English queries (right window read 30% → 80%).
- 2026-12-03 Encrypted hourly file backup to R2 (library, figures, reports); bold/italic key terms in reports; Aya portrait header in PDFs.
- 2026-12-03 Scheduled research through agent_harness.core timers (harness v0.4.0, phase 4); chat tool `schedule_research`; old research runs, worktrees and merged branches cleaned up.
- 2026-12-02 Research report figures:
  - each figure has the paper's caption and a source line, "Source: [W1] p. 3", with the page linking to the PDF at #page=N;
  - claim citations carry linked pages;
  - crops are column- and graphics-aware.

  Live run fixes: PDF parser import path, English queries, library relevance cut-off, split-word quote matching, fair worker shares.

## 2026-12-02 — Report figures, formulas, icon diagrams

- `29941595`: cited papers' figures offered by caption and placed per section; formula transcription
  rule (extract → writer → reviewer); diagram pictograms and layout. Synthesis v8-figures.
- Harness phase 2 live: sandbox PR #1 fixed and pushed after approval; CI green.

## 2026-11-18 — Full-suite isolation and offline acceptance

- Replaced implicit personal-library dependencies with temporary authored catalog
  metadata and release-shaped evaluator fixtures. Preserved catalog-wide alias,
  correction, ambiguity, sticky-focus, adapter and source-identity assertions.
- Removed production snapshot reads; disabled dotenv before app imports; added
  direct/encoded-URI production database rejection regressions. Frozen release
  counts/checksums remain unchanged and require an explicit external fixture root.
- Exercised actual static HTTP, redirect/audit and SSE handlers with an in-process
  transport. Socket permissions no longer fail those tests; streaming deadline
  and child-thread teardown checks remain active.
- Full backend **2789 passed, 0 failed, 0 errors, 13 skipped** (322.50 s).
  Eight R3 acceptance checks passed (12.98 s), including 8→12 expansion,
  300/341-card request bounds, contextual extraction, complete source register,
  promoted-asset metadata and checkpoint reuse. Graphify/whitespace checks pass.
- No runtime product/model changes, production data/services, PDF/Typst output,
  sealed research evaluation, staging or commits in this correction.

## 2026-11-18 — R3 independent review fixes

- Removed the blocking publication-lock retry loop. Async lock retries retain
  the synchronous, short ownership/deadline fence and atomic durable delivery.
  Contention tests cover responsive heartbeat/API ticks, renewed leases,
  cancellation winning publication, and interruption while still locked.
- Canonical interim cards retain merged question associations and valid rendered
  citations despite whitespace-equivalent quotes. List/object outline identities
  fail as contract errors and replay as labelled interim exports without calls.
- Persisted one active accounting interval in existing report JSON checkpoints;
  guarded ownership/token checks update total/report time together. Four fake-clock
  cases cover model/scheduler interruption and lease loss, concurrent billing once,
  stale-owner rejection and closed intervals excluding ordinary idle time.
- Acceptance **660 passed, 0 failed** (139.14 s); explicit metrics gate **3 passed**.
  Twelve reviewed sections: 31 total / 27 report lead calls, 100 worker calls,
  24 pages, 7.53 s. Complete requests: 30,489 chars; 300/341 cards: 93,372/93,426.
  Graphify refreshed without model calls. No production changes or commits.
- Full backend **2699 passed, 90 failed, 4 skipped, 2 errors** (274.73 s),
  compared with baseline **2689 passed, the same 90 failures and 2 errors,
  4 skipped** (216.73 s). Exact comparison matches all 92 failure/error IDs;
  unavailable catalog/evaluation fixtures and sandbox sockets remain unresolved.

## 2026-11-18 — R3 report integration

- Wired the reviewed service to existing scheduler/client/model policy, durable
  report metadata and atomic answer/status/research-stage persistence.
- Added persistent full-depth call/time reservations, funded question admission,
  independent collection/report controls, finish/backoff handling and cached resume.
- Added compact question outlines, bounded evidence selection, primary-first parallel
  write/review pairs, accepted-only deep overview and context-fingerprinted extracts.
- Registered survey-depth role instructions: cross-source comparison and evaluation,
  evidence limitations, research gaps and labelled experiment proposals. Renderer
  owns citations, safe links and the complete read/unreadable source register.
- Staged immutable revisions before the lease/deadline transaction; preserved orphan
  recovery, no-overwrite validation, staging cleanup and portable retained assets.
- Scripted 8→12: twelve reviewed sections, 31 total lead calls / 27 report calls,
  100 worker calls, 24 pages, 7.84 s. Complete-request maxima: 30,489 chars;
  300 cards/80 sources: 93,372; 341 cards/89 sources: 93,432. Not quality scores.
- focused **650 passed, 0 failed** (150.52 s); full backend **2689 passed, 90 failed, 4 skipped, 2 errors** (227.74 s). Control: **2638 passed, the same 90 failures and 2 errors, 4 skipped**; all 92 failing/error IDs match. Isolated database/workspace fixtures and production-DB
  connection rejection; Graphify AST refresh and whitespace checks completed.

## 2026-11-14 — Five independent full-text blocking findings

- Replaced unchecked `spans.tmp`/`parsed.tmp` writes with a shared exclusive,
  no-follow, directory-anchored atomic writer; text checkpoints use it too.
  Regressions preserve outside targets and previous checkpoints on a forced
  temporary-name collision.
- Quantitative vision claims require native evidence even with word numbers,
  ordinal fractions and ratios/multipliers. Extraction-to-report tests cover
  rejection and native controls; English/Vietnamese rendering keeps generated
  qualitative provenance and avoids source-quotation formatting after cleanup.
- Landing 403/404/timeouts no longer hide accessible supplied/repository PDFs;
  recognized scholarly URLs and cancellation/deadline controls have regressions.
- Legacy `research/<task>/<source>.txt` migrates only from the exact stored
  source-owned path while the workspace lease is held; rename-before-pointer
  crashes replay safely. Resume, lease loss, terminal deletion, symlink/path
  rejection and report/export preservation use isolated files and databases.
- Terminal sweeping isolates filesystem/path/promotion failures per run and logs
  them without completing the cleanup receipt. Worker regressions prove another
  run cleans up and unrelated tasks execute/deliver. Existing promotion-replay
  checks now assert logged failure instead of propagation, retaining all journal,
  receipt, original-image and successful-retry assertions.
- The report contract was absent here and read from the main checkout. The
  requested synthesis/reporting test files were also absent; added these offline
  provenance regressions there without importing the separate R3 implementation.
- Required six-file command: **384 passed**, 5 dependency deprecation warnings,
  67.68 s. Additional store checks: **10 passed**. `APP_DATA_DIR` was explicitly
  quarantined before pytest startup, preventing conftest's production snapshot.
  Graphify AST update and `git diff --check` passed; no staging or commits.

## 2026-11-14 — Full-text cleanup and quote review

- Restricted scratch deletion to the owned `fulltext/` subtree; verified actual
  source text/spans/images and temporary caches disappear while reports, evidence,
  nested exports and cited images in the same run directory survive all terminal states.
- Kept case in the shared quote matcher used by `check_card` and provenance;
  wrong-case units fail, correct-case typography variants pass. Updated the legacy
  case-insensitive quote expectation and retained its typography acceptance check.
- Migrated a durable cleanup receipt, queried only unfinished terminal research
  runs, and committed the receipt after promotion/deletion/checkpoint cleanup.
  Worker-tick regressions cover repeated cleanup, restarts/migration and interrupted
  promotion before copy and after atomic replacement.
- Store/worker gate: **42 passed**. The exact requested full-text/runner/search
  command (`PYTHONPATH=..`, shared backend venv, `-p no:cacheprovider`) passed:
  **283 passed**, 5 dependency deprecation warnings, 57.47 s. Graphify AST refresh
  and whitespace checks passed. No staging or commits.

## 2026-11-14 — Full-text research implementation and offline adversarial gates

- Added supervised canonical PDF parsing, source/revision aliases and acquisition
  coverage, durable figure dispatch/checkpoint tables, native/vision quote provenance,
  guarded terminal cleanup and recoverable report-image retention. No library ingest
  service or model/settings change; R3 was deliberately excluded.
- General parser fixes: keep native pages absent from Docling's page map, respect
  disabled table OCR, and recover rows when a short caption was folded with its data.
  Native page/table extraction proceeds independently of the optional vision budget.
- Adversarial tests cover scholarly/meta links, explicit version conflicts, long
  paywalls, late native evidence, ellipsis/ambiguous/mixed-origin quotes, globally
  matching hallucinated numbers, reservations/resume/quota, actual parser ownership,
  cancellation and parent death, converging downloads, promotion crash replay,
  path/symlink rejection, retained image API/report warnings and library immutability.
- Validation: required isolated eight-file command **319 passed, 0 failed (60.74 s)**; additional
  `test_rag.py`, `test_document_processing_service.py`,
  `test_document_identity_lifecycle.py`, `test_task_worker.py`,
  `test_lightrag_ingest.py`: **126 passed, 0 failed**. `APP_DATA_DIR` explicitly isolated
  for every test invocation; no sealed suite opened. Initial factory extraction
  bypassed three legacy vision mocks and attempted gateway connections; shared
  constructor injection was restored before the successful final gates. Full-text
  tests fail on unmocked HTTP calls; no live quality evaluation was performed.
- Graphify initially had no graph; `graphify update .` successfully built AST nodes
  without API calls. No staging, commits, pushes, deployment or merge.

Exact required validation (worktree root; **319 passed, 0 failed**, 6 dependency
warnings, 60.74 seconds):

```sh
cd backend && APP_DATA_DIR=/private/tmp/aya-fulltext-codex-isolated PYTHONPATH=. '/Users/vutl2004/Documents/My Agent'/backend/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_research_fulltext.py tests/test_research_runner.py tests/test_research_store.py tests/test_search_sources.py tests/test_llm_scheduler.py tests/test_figure_enrich_context.py tests/test_docx_parser.py tests/test_markdown_parser.py
```

Additional affected-code gate used the same environment/interpreter and these files:
`tests/test_rag.py tests/test_document_processing_service.py tests/test_document_identity_lifecycle.py tests/test_task_worker.py tests/test_lightrag_ingest.py`
→ **126 passed, 0 failed**, 2 dependency warnings, 43.00 seconds. Total across these
non-overlapping final gates: **445 passed, 0 failed**. Graphify AST and whitespace
checks passed; the installed Graphify/skill version mismatch emits a warning only.

## 2026-11-14 — Deep research quality fixes (step 1)

- Role instructions for every research model call (`research_prompts.py`); the runner used
  to send only a `RESEARCH_<ROLE>` marker. Rejection reasons per card; report lists cited
  sources only; claims with numbers missing from their quote are dropped; hosted search
  asks for a source list and snippets are cleaned.
- Same live quick question before → after: kept cards 6 → 12, all on topic (35 in the
  middle run, with off-topic papers before the relevance rule); rejection 76% → 48%;
  answered subquestions 2/4 → 3/4.
- Agent harness moved to its own public repo `vutl/Agent-Harness` (`ah` CLI); Aya has
  `.agent-harness/config.toml`. Its first real run (a safety change to `ah clean`) went
  plan → review ×3 → execute → tests → review → guarded merge; CI green on Ubuntu/macOS.

## 2026-11-14 — Deep research R2 orchestrator

- Research task kind, store, parallel read-only workers with quote-checked evidence cards,
  stop rules, chat-priority LLM scheduler with quota back-off, `/research` API, interim
  report; resume mid-round. Full suite 2503 passed.
- R0 sealed research suite `~/.aya/sealed/research-v1` written by an independent agent.


## 2026-11-13 — R1 search navigation and fallback review

- Preserve provider-returned URLs for navigation/citations while using canonical
  keys to deduplicate and rank provider agreement.
- Base fallback and search success on usable URL hits, retaining citation-free
  Codex summaries separately with the existing unverified label.
- Added original-URL fetch regressions for `www`/trailing slashes and repeated
  query parameter order, plus citation-free text/refusal responses with successful,
  empty, failing and unconfigured DuckDuckGo fallback. Source tests: **75 passed**.
- Required full suite: **2343 passed, 3 skipped, 4 failed + 2 errors**; all six
  failures/errors are existing eval-runner loopback binds denied by the sandbox.
  Graphify and whitespace checks passed. Git staging cannot create the worktree
  `index.lock` (`Operation not permitted`), so the changes remain uncommitted.

## 2026-11-13 — R1 model-facing research output

- Fixed the shared tool-loop formatter rather than individual research handlers:
  citation snippets supplement substantive content instead of replacing it.
  Content over 16,000 characters keeps its complete artifact and bounded preview.
- Offline integration tests inspect actual model messages for two papers'
  authors/years/venues/citation counts/IDs/PDF URLs, two Wikipedia extracts longer
  than their snippets, and a Codex summary with its unverified label; each runs
  with streaming and whole-turn clients. Updated generic artifact regressions.
- Focused source/tool-loop/assistant-core suite: **145 passed, 0 failed**.
  Required full suite: **2329 passed, 3 skipped, 4 failed + 2 errors**, all six
  from existing eval-runner loopback binds denied by the sandbox. Graphify AST
  refresh and whitespace checks passed. Commit blocked by sandbox denial of
  Git's worktree `index.lock`; changes remain unstaged.

## 2026-11-13 — R1 review fixes

- Fixed truncated PDF parsing with bounded streaming (30 MB), explicit oversize
  errors and a generated PDF whose requested page follows 4.3 MB of data.
- Keep successful short PDF page ranges instead of replacing them with Jina's
  whole-document text. Preserve title/markers and existing HTML reader fallback.
- Prefer paper identifier aliases over titles; reject conflicting title matches
  and avoid ambiguous title-only bridges between separate identities.
- Added both research tools to the read-only handoff allowlist; expanded the
  streaming/whole-turn regression for each tool and both routing handoffs.
- Focused source/router-bypass/tool-loop suite: **205 passed, 0 failed**;
  Graphify AST refresh and whitespace checks passed.
- Required full suite: **2322 passed, 3 skipped, 4 failed + 2 errors**, all six
  from sandbox-denied loopback binds in existing eval-runner tests. Git staging
  is denied at `.git/worktrees/r1-search-sources/index.lock`; no commit created.

## 2026-11-13 — R1 web and research sources

- Added Codex/Tavily/Serper/Exa/Brave/Jina/SearXNG/DDG adapters; first-two concurrent
  searches, sequential supplementation, DDG last resort, URL agreement ranking,
  persistent per-provider caps (Serper lifetime) and auth/quota cooldowns.
- Added PDF paging and guarded Jina reader fallback, academic metadata merging
  across DOI/arXiv/title aliases, Wikipedia summaries, registry labels/rate limits,
  provider status API, configuration docs and offline HTTP/PDF regressions.
- Search-model selection follows the approved gateway model policy; credentials
  remain in request headers and never appear in provider status or error output.
- Focused source/capability/model validation: **93 passed**. Required full suite:
  **2305 passed, 3 skipped, 4 failed + 2 errors** (sandbox-denied loopback binds).
  Graphify AST refresh and whitespace checks passed; Git staging is denied at
  `.git/worktrees/r1-search-sources/index.lock`, so no commit could be created.

## 2026-10-28 — P1.10 optional router bypass

- Validation review: defer handoff closure until handler entry. Unknown tools,
  malformed JSON and schema rejections retain both handoffs; handlers that start
  still prevent routing replay even if they fail. Expanded temporary-DB HTTP
  regressions cover both clients and handoffs, narration reset, unchanged original
  routing/planning and retained schemas. Focused checks: **128 passed, 0 failed**.
- Full backend suite after validation review: **2244 passed, 3 skipped, 4 failed
  + 2 errors**; all six are sandbox-denied eval-runner loopback binds. Graphify
  AST refresh and whitespace checks passed. Git staging remains blocked at
  the worktree `index.lock`; validation-review changes remain uncommitted.
- Latency review: extracted the pure request/state/scope precheck and run it
  before gate catalog/content lookups, preserving signal precedence. A temporary-DB
  HTTP regression checks focused results turns with the flag on/off: no gate
  catalog read or whole-library content scan, and retrieval retains paper focus.
  Bypass suite: **82 passed**; Graphify AST refresh and whitespace checks passed.
- Review: resolve handoffs before executing tools; remove handoff schemas once
  work starts and reject late control calls inside the existing loop, without
  tool cards or execution charges. Completed actions, trust and budgets stay intact.
- Review: normalize both catalog/title tokens and task tokens before splitting
  words, preserving acronym case. Added NFC/NFD title, filename and input cases.
- Added temporary-DB reminder → late plan/library handoff regressions for streaming
  and whole-turn clients; verify one side effect, retained receipt and step limit,
  no reset, planner or router replay.
- Added deterministic signals for conversation/scope documents, local/vague/visual
  references, resume/comparison, named terms/IDs, folded distinctive title/filename
  tokens, request mode/collection and client/tool capability. Catalog errors retain routing.
- Added bypass-only handoff schemas and loop interception before any mixed-batch
  execution, with narration reset and original-message routing/planning continuation.
  Planned tasks keep their existing capabilities and persisted tool allowlist.
- Added gateway fallback before the first public delta and persisted bypass/signal/
  handoff/first-delta telemetry. Default flag false; model settings unchanged.
- Fake-client tests cover signal isolation, title acronyms/diacritics/stopwords,
  streaming/whole-turn clients, unchanged document/social routes, routing-event
  equivalence after library handoff, planning, mixed batches, gateway and catalog failures.
- Required full backend command after latency review: **2230 passed, 3 skipped, 4 failed + 2 errors**,
  all six from existing eval-runner socket binds denied by the sandbox. Final focused
  bypass checks: **82 passed, 0 failed**.
  Graphify AST refresh and whitespace checks passed. Live acceptance belongs to the head agent.
- Requested commit blocked: sandbox denies creation of
  `.git/worktrees/p1-10-router-bypass/index.lock`; implementation, tests and notes remain unstaged.

## 2026-10-27 — P1.9 stream the agent route

- Review fixes: adapt pending tool calls to the desktop's started-card contract,
  replacing placeholder arguments under the same call ID; reconcile authoritative
  final answers with partial streams using message.reset when needed.
- Empty final reports retry through the shared streaming client's bounded policy;
  leading whitespace stays hidden and visible text prevents retries. Added desktop
  consumer, attached-report failure, empty-then-success and exhausted-retry regressions.
- Added OpenAI-compatible tool SSE assembly (text, call starts, argument deltas,
  final ToolTurn), shared whole-turn parsing and retries only before public output.
- Forward live answer deltas/pending tool cards through the loop and API; retain
  narration and compute citations on the complete answer without replaying text.
- Stream final task reports while keeping step control messages nonstreaming;
  reconcile task fan-out ordering and missed deltas for attached chats.
- Offline regressions cover progressive delivery, tool-card ordering, narration,
  repaired arguments, empty output, malformed streams, retries, private step JSON,
  report persistence, late attachment and overflowing event queues.
- Validation after review fixes: required backend suite **2064 passed, 3 skipped, 0 failed**;
  Graphify AST refresh and whitespace checks passed.
- Review-fix commit blocked: sandbox denied creation of
  `.git/worktrees/p1-9-streaming/index.lock`; the seven changed files remain unstaged.

## 2026-10-27 — P1.4 quick triage, validation, rate limits and worker follow-ups

- Added router-first planning triage, safe leading-object JSON repair and schema
  validation, shared monotonic rate windows for web/code tools, and repaired-call receipts.
- Added event-driven task wakeups on start and every resume, filtered internal
  execution notes from public events/inspection, and bounded retry evidence per step.
- Persist completion before channel dispatch and deduplicate each notification/channel
  durably. Offline tests cover router selection/fallback/deadline, argument failures,
  rate window boundaries, sync-thread wakeups, retry evidence, private history and
  crashes after external sends.
- Validation: required backend command **2006 passed, 3 skipped, 0 failed**;
  worker/task API checks **153 passed**; Graphify AST refresh and whitespace checks passed.
- Commit blocked by sandbox denial of `.git/worktrees/p1-4-speed/index.lock`;
  changes remain unstaged for the head agent to commit.
## 2026-10-27 — P1.8b blocking review fixes

- Enforce/persist per-task assistant tool scope and fail out-of-list calls;
  reset discarded streamed answers; merge durable results/DB output payloads
  into judge evidence and deduplicate final persisted step completions.
- Separate goal submission time from the startup-inclusive deadline, and use
  recursive type-aware JSON equality with CSV coercion confined to CSV checks.
- Added synthetic regressions for every finding in `test_agent_eval_runner.py`;
  focused runner/task/worker checks: 146 passed (6 socket tests excluded).
- Full backend run with existing virtualenv dependencies: 2050 passed, 3 skipped;
  4 failures + 2 errors are denied loopback binds. Graphify update passed;
  commit blocked by sandbox denial of the worktree Git `index.lock`.

## 2026-10-27 — P1.8b agent eval runner (suite sealed outside the repo)

- Backend eval mode (env only, off by default; refuses the production data dir, warns at startup):
  `AYA_EVAL_WEB_ALLOW=host:port` opens `web_fetch` to exactly that fixture server, and
  `AYA_EVAL_STUB_MACOS=1` makes Notes/Calendar/Apple Reminders/open_app/open_url/Spotify/notify record
  to `$APP_DATA_DIR/eval_calls.jsonl` (`app/core/eval_mode.py`).
- `scripts/run_agent_eval.py --suite DIR --out DIR [--only ids] [--model M]`: MANIFEST check, fixture web
  server on :8765, per-task HOME/data/backend, approvals per `approval_policy`, `restart_after_step`,
  wall-clock cap, `results.jsonl` + `report.md` (Wilson 95%). Evaluators in `scripts/agent_eval_lib.py`.
- `scripts/judge_agent_eval.py --run DIR`: `judge_rubric` criteria via the `judge_ag` harness role.
- Tests: `backend/tests/test_agent_eval_runner.py` (synthetic fixtures in `backend/tests/fixtures/agent_eval/`).
  Not yet run end to end against a live backend and the real suite.
- Review fixes: steps counted by distinct `step_id`; the suite's `max_steps` is sent as
  `AgentRunRequest.max_steps` (task budget / tool-loop allowance) and overruns fail the task; tool calls
  merged by (tool, args) identity; `network_host` is judged from the eval-mode audit
  (`$APP_DATA_DIR/eval_network.jsonl`, every redirect hop); one absolute deadline (startup, stream, restart,
  polling) with a watchdog; the judge sees outcomes and changed-file contents and rejects malformed replies.

## 2026-10-25 — P1.6b interaction primitives on the task runner

- Re-applied the P1.6 primitives on the runner: `TaskStore.user_interaction` (atomic
  ask/answer), `services/task_interactions.py` (resume triage), runner `ask.user` handling,
  artifact handles on `tool_result` events, `notify` truthfulness. Tests:
  `test_assistant_core.py`, `test_task_interactions_stream.py` (resume through the worker,
  restart, triage fallback, new request, macOS failure).

## 2026-10-25 — P1.2 step budget review fix

- Enforce remaining step allowance before execution, keeping unstarted steps
  pending and persisting received completion evidence before budget reporting.
- Added real-file regressions at several step limits and fake-clock coverage
  for preserving done/blocked/need-user notes at a post-answer budget stop.
- New regressions reproduce five failures on the previous runner; targeted
  task-runner suite passes all 45 tests with the fix.
- Validation: required backend command **1798 passed, 3 skipped, 0 failed**;
  Graphify AST update and whitespace checks passed. Commit remains blocked by
  sandbox denial of the worktree Git `index.lock` write.

## 2026-10-25 — P1.2 report budget review fix

- Charge final-report elapsed usage before finalizing; report overruns emit the
  budget event and keep `waiting_user`, preserving TaskStore budget semantics.
- Added fake-clock coverage for below/at/above-limit reports and tasks already
  stopped on a budget, including final SSE state and no duplicate budget events.
- Validation: required backend command **1792 passed, 3 skipped, 0 failed**;
  Graphify AST update and whitespace checks passed. Commit remains blocked by
  sandbox denial of the worktree Git `index.lock` write.

## 2026-10-25 — P1.2 foreground task runner

- Added one-call triage/planning, sequential execution through the existing tool
  loop, up to two replans, persisted usage/events and evidence-based final reports.
- Agent chat emits `task.created`, `task.updated` and cursor-based `task.event`;
  tool audits link to the task. Questions and budget limits leave `waiting_user`.
- Cancellation/disconnect guards cover step/tool boundaries and approval waits;
  source IDs and untrusted-output approval requirements persist across steps.
- TaskStore semantics are unchanged: the runner merges completed steps on replan;
  overlong goals keep the ordinary path rather than truncating the goal.
- Offline scripted regressions cover planning, replans/cap, questions, budgets,
  malformed status, cancellation, approvals, SSE/citations and persisted audit links.
- Validation: required backend command **1788 passed, 3 skipped, 0 failed**;
  Graphify AST update and whitespace checks passed.
- Commit blocked: sandbox denies the worktree Git `index.lock` write; changes
  remain unstaged for the head agent to commit.
- Remaining: head-agent isolated-stack live check; P1.3 background execution and
  P1.6 next-message resumption (TODO at the waiting-user branch).

## 2026-10-25 — P1.1 task foundation

- Added tasks/task_events and idempotent `tool_calls.task_id` migration, parsed
  task dataclass, guarded state machine, plan/step edits, ordered events, usage
  accounting and atomic running-task leases.
- Registered `/tasks` inspection/create/lifecycle endpoints using the settings dependency;
  resume checks paused status atomically. Documented future chat SSE payloads.
- Added isolated SQLite/API regressions, including all 64 state pairs, concurrent
  event writers and lease claims, rollback on event failure, migration replay,
  full event history and preservation after conversation deletion.
- Required backend command: **1753 passed, 3 skipped, 0 failed**; Graphify AST
  update and diff whitespace check passed. Git staging/commit is blocked in this
  session by sandbox denial of the worktree's Git `index.lock` write.
## 2026-10-25 — P1.5 capability sheet and routing

- Grouped all first-party tools, with registry-derived cached vi/en summaries,
  label fallback for unknown groups and approval guidance. The description-only
  registry needs no library searcher; chat adds the app's library summary.
- Chat system messages and agent tool loops share capability descriptions;
  file_qa/research system and document prompts do not receive the sheet.
- Strengthened action-versus-ability routing without keyword dispatch; added
  registry, language, cache, allowlist, prompt-isolation and offline SSE tests.
- Review follow-up: restrict greeting shortcuts to complete social greetings;
  fake-LLM regressions cover prefixed actions with tools allowed/disallowed,
  plus standalone greetings that still skip the model. The public-corpus guard
  verifies actual model calls instead of assuming a fixed shortcut count.
- Further review (2026-10-25): require complete-message matches for every
  personal-question/banter shortcut; ambiguous open-ended questions reach the
  router. Added 38 vi/en regressions for social-prefixed actions, tool allowlist
  gates and complete social messages that still bypass the model.
- Required backend command after further review: **1725 passed, 3 host-capability skips**,
  zero failures. Graphify AST update and diff whitespace check passed.

## 2026-10-25 — Voice Plan A

- Further cleanup audit: suppress code fences nested in lists and blockquotes,
  match complete inline backtick delimiters, retain nested link labels and drop
  balanced URL targets (including escaped parentheses). Added 16 regressions,
  including an API check that code-only input never reaches translation/audio.
- Follow-up audit: anchor configured sidecar paths before changing cwd, keep
  the venv interpreter symlink, and parse fenced code without leaking incomplete
  opening labels or dropping prose after inline code. Added offline regressions
  for path handling, fence boundaries and runtime HF environment flags.
- Added the isolated TTS package, online idempotent installer, offline engine
  startup, policy-approved reference clones and per-engine synthesis locks.
- Registered speech status/voices/WAV proxy, configured-router Japanese
  translation, settings and lifespan-only process supervision with restart limits.
- Added fake-engine/transport/process tests, isolated test DB initialization
  from production data, and capability-check Seatbelt tests on restricted hosts.
- Required checks after further audit: backend 1626 passed / 3 host-capability skips; sidecar 41
  passed; no failures. Graphify AST update and diff whitespace check passed.
- PCM WAV encoding uses stdlib `wave` because the required backend test venv
  lacks `soundfile`; engine audio processing still uses the dedicated TTS env.

## RAG release candidate — 2026-10-22 (Claude)

- Sealed v4 85.3% and v5 86.5% (independent corpora/questions, one run each),
  0 fabricated, ≤4.2% false abstention; acceptance 60/60, vague-ref 45/47.
- Router decides loose/unresolved/shared names, vague and ambiguous references
  (asks when "the other one" is ambiguous), unlisted documents and versions;
  catalog titles hardened; ingest robust to stuck vision calls, interrupted
  revisions and restarts; LLM calls retry empty completions.

## Sealed v3 and its fixes — 2026-10-21 (Claude)

- Sealed v3 run once: 81.6% (CI 72–88), 1 fabricated, 13.8% false abstention.
- Router checks loose catalog name matches; scanned-page tables OCR'd by
  region; "show me" is not an image request; unlisted documents named as
  missing; ingest vision deadline; interrupted-revision retry.

## RAG on GPT-6, citations, OCR, routing — 2026-10-19 (Claude)

- Model router resolves vague document references; named document sets and
  one-sided comparisons are covered whole; per-document hybrid priority
  passages per sub-question lead long documents.
- [S#] citations (answer, verifier, UI chips, history); Apple Vision OCR with
  table rows for scans; offline end-to-end stream tests.

## Verifier and comparison fixes — 2026-10-16 (Claude)

- Post-verifier: whole documents ranked first among its sources; only stated
  values are checked (not years, counts, model names like ResNet-18); a
  removal or number-dropping rewrite of a line whose values are all in the
  sources is ignored.
- Title acronyms are aliases even when they spell app words ("RAG").
- English questions get an explicit answer language, restated after sources.

## Misspelled names, real titles, formulas, post-verify — 2026-10-14 (Claude)

- Sticky focus survives dataset/metric names; entities switch papers only when
  they resolve to exactly one other document.
- Real catalog titles (`app/catalog/titles.py`, backfill script, applied to
  production with backup); fuzzy + description name resolution; router may
  return `library_document`.
- Wrong table numbers yield to the described table, with a correction note.
- KaTeX formulas; Unicode math letters normalized for search; formula facet.
- `ANSWER_VERIFY_MODE=post`: stream first, one Sol call fixes only flagged
  lines. Live: 6 legacy false flags all kept, 0 errors.
- Quota retry (same model) for 9router round-robin accounts.

---
Older entries (before 2026-10-13): `docs/archive/handoff-history/04-DONE-before-2026-10-13.md`.

## 2026-12-01 — Immutable Typst/PDF research exports

- Shared lossless dollar scanner and mathematical allowlist preserve cited inline/display LaTeX through section, overview and table validation; whole-field prohibitions, evidence checks and cell boundaries remain enforced.
- Shared accepted-content traversal renders localized Markdown/Typst with finding labels, coverage warnings, adjacent provenance-labelled figures and linked cited-source entries. Untrusted Typst fields use quoted text values.
- Cached MiTeX 0.2.6, embedded fonts and bounded cancellable compilation provide literal formula fallback and Markdown publication when PDF is unavailable. V2 manifests hash final Typst/PDF and retain immutable compiler outcomes; v1 exports remain supported.
- Reporting prepares outside the event loop, drains cancellation, exposes Typst/PDF metadata and retains the existing lease/deadline publication fence and runner reserve.
- Validation: full backend suite **2874 passed, 13 existing optional-fixture skips, 0 failed**; focused acceptance **465 passed**, then final synthesis/reporting/PDF regressions **96 passed** (real offline Vietnamese compilation included; total review-item length cap retained). `typst --version`, embedded-font listing, Graphify update and `git diff --check` succeeded. No production database access; R4b remains pending.

## 2026-12-01 — Report export review fixes

- HTML attribute detection preserves cited comparison/conjunction formulas through sections, overview and table review; actual tags, whole-field prohibitions and evidence checks remain enforced. Validation/rendering policy versions changed for checkpoint/export identity.
- Typst figures fit both page dimensions with measured caption reserve and aspect ratio intact. The app parses only generated report-table markup into React cells, preserving formula pipes/newlines and source destinations without mounting arbitrary HTML.
- Validation: full backend **2933 passed, 13 optional-fixture skips, 0 failed**; acceptance **516 passed**, final app/PDF/reporting regressions **65 passed**. Compiled portrait bounds, MarkdownBlock tables and delivered Markdown fallback are covered; TypeScript, Graphify update and diff checks passed. No production database access; R4b remains pending.

## 2026-12-01 — Chained math comparison review fix

- Shared math admission distinguishes bare comparison chains by surrounding operands; synthesis checks HTML outside admitted spans without rejecting `$a<b-c>d$` or `$a<b>c$`. Attributes, closing tags, controls and whole-field evidence restrictions remain enforced; policy/checkpoint versions were bumped.
- Added inline/display section, model/extracted overview and table regressions, plus HTML/control rejection checks. R4b remains pending.
- Validation: full backend **2978 passed, 13 optional-fixture skips, 0 failed**; focused math/synthesis **171 passed**. Typst/font checks, Graphify update and `git diff --check` passed; tests retained production-database isolation.
- 2026-12-02 — R4b report side panel and report card; ```chart/```mermaid/```svg rendering in chat with prompt guidance; numeric grounding masks visual layout; make_document tool (PDF via Typst, docx, tex, LaTeX PDF via tectonic, md).
- 2026-12-02 — Research report visuals: reviewed comparison tables, charts drawn only from reviewed table cells, reviewed diagrams; SVG in the Typst PDF; cleaner Typst tables.
- 2026-12-02 — Live standard run 65e3f1df; paper-figure selection by the visuals step; shared crops for duplicate captions; placeholder source titles; SVG icon set; drawing-request routing fix.
- 2026-12-02 — Research report voice rewrite (synthesis v7: briefing voice, block styles, conclusions first, compact citations); ANSWER_STYLE for chat; MarkdownBlock stall fix.
- 2026-12-02 — Research breadth (abstract batches, capped full reads), source quality tiers, evidence-strength tags, long-section trim fix.


### 2026-12-08 — S3b implementation (acceptance pending)
- Added private atomic scoped-answer storage with process locking; same-context lookup, facts/options/cardinality invalidation, inactive legacy/unknown applicability, paired answer/save routes and value-free answer audit. Approved answer model stays cx/gpt-6.1-sol on the OpenAI-compatible 9router client.
- Added read-only certificate derivation, private profile defaults, metadata-only project entries; section writes now use per-control snapshots, field-bound confirmation and per-endpoint partial date ownership. Added ud/ARIA/atsx/ant/native question discovery, exact choices, dropdown finalizers, context/run guards and panel overrides. Updated fixtures and docs.
- Backend: 86 passed, 1 skipped. Extension: typecheck/build pass; 3 ownership tests pass; 30 fixture/e2e tests fail in setup due sandbox listen EPERM. No claim of completed browser acceptance; no staging, commits, production services or production-data writes.

- 2026-12-08 — S3b review mechanisms and regressions added for negative/uncertain authorization, exact UD class structure, job_post_detail/city_info, general self-ID phrasing, subjective agreement surveys, all language levels and fallback saved scopes. Backend 107 passed/1 skipped; extension typecheck/build and 7 in-process checks pass; Graphify updated. Browser fixture acceptance remains unverified.

