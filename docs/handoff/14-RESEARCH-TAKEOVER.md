# Deep research takeover — 2026-11-18

## 2026-11-18 — Offline full-suite correction and remaining external gates

The default backend command now exits successfully without a production-library
snapshot: **2789 passed, 0 failed, 0 errors, 13 skipped, 7 warnings** in
**322.50 s**. The skips are explicit prerequisites, not passing assertions:
ten frozen external-data checks need a supplied evaluation snapshot, and three
existing code-sandbox tests cannot nest Seatbelt in this host sandbox.

- Session setup disables dotenv before importing app settings and creates fresh
  temporary runtime/workspace roots. It no longer reads/copies an installed DB
  or WAL. The connection guard rejects direct and percent-encoded production
  SQLite paths; isolated files and memory URIs have positive controls.
- Catalog tests use authored navigation metadata, including ambiguous names,
  shared topic words, method aliases and separate collection membership. Their
  corpus-wide and sticky-focus assertions remain active. The compact-name test
  helper decomposes accented characters before removing separators.
- Small authored MTRAG/MMLong/SPIQA/other adapter inputs exercise actual loaders,
  positive/zero qrel handling, version/source failures, native ZIP pixels, full
  artifact membership, deterministic catalog generation and unscoped routing.
  They contain no reconstructed paper results or downloaded benchmark claims.
- Socket-bound tests use an in-process HTTPX transport around the real HTTP
  handlers. Redirect hops, declined/forbidden requests, host auditing, SSE
  events and timeout/teardown assertions still execute. No app server started.
- Exact upstream counts/checksums, the upstream scorer and corpus-dependent
  qrel resolution retain their assertions behind `--eval-fixture-root`.
  Source-independent proposal/audit checks continue to execute by default.
  Requesting an invalid or production fixture root fails instead of skipping.

Count reconciliation:

- This checkout reproduced **2699 passed, 90 failed, 2 errors, 4 skipped** in
  **267.29 s** before the fixture corrections: **2795 collected**.
  Failures/errors were 65 catalog, 4 history/focus, 17 evaluator-data and
  6 socket cases (4 failures + 2 setup errors).
- The supplied **2772 passed, 22 failed, 1 skipped** also totals **2795**.
  Its summary alone has no per-test IDs, so an exact ID-level comparison cannot
  be asserted. The 90-failure run additionally exposes catalog availability,
  parametrized cases and socket restrictions; neither old run was green.
- Of this checkout's 92 original failures/errors, **84 now pass** and **8
  frozen-release checks are explicitly skipped** pending external inputs.
  Seven added cases comprise six passes and one additional corpus-resolution
  gate. Thus **2802 collected = 2789 passed + 13 skipped**. This records the
  narrower offline pass honestly; it does not attest execution of every gate.

Reproduce from `backend` with `PYTHONPATH=..` and the approved existing Python:

```bash
AYA_R3_TEST_ROOT=$(mktemp -d /tmp/aya-r3-tests.XXXXXX)
export APP_DATA_DIR="$AYA_R3_TEST_ROOT/runtime"
export ASSISTANT_WORKSPACE="$AYA_R3_TEST_ROOT/workspace"
export PYTHONDONTWRITEBYTECODE=1 DOTENV_DISABLED=1
PYTHONPATH=.. '/Users/vutl2004/Documents/My Agent/backend/.venv/bin/python' \
  -m pytest -q -p no:cacheprovider
```

For the external checks, add `--eval-fixture-root=/path/to/isolated/retrieval_eval`.
That root holds the frozen conversational files, optional read-only
`catalog.sqlite`, and the pinned `public/raw` release trees. It must not point
into production `data/`. Missing required files still fail when the option is
provided; the default run does not silently manufacture release-sized corpora.

R3 measurement gate: **8 passed** in **12.98 s**. Real scripted synthesis expands
eight questions to twelve reviewed primary sections, preserves the reservation
of 31 calls, and records 31/40 total lead calls (27 report), 100 worker calls,
24 pages and **7.074 s** execution. Captured complete-request maxima:
**30,489 chars** (expansion), **93,372** (300 cards / 80 sources), **93,426**
(341 cards / 89 sources), all below 250,000.

Rendered contextual-overview capture preserves the exact approved headings:

```markdown
### Pump A in cold weather
Consumption was 42 watts. [W1]
### Pump B in warm weather
Consumption was 42 watts. [W2]
```

Those are authored test measurements. Source-register captures include linked
full-text, abstract-only, legacy/partial-unknown, unreadable and zero-card library
entries, marked cited/uncited honestly. Service/runner assertions verify durable
`report_status`, `verification.coverage`, all three export paths, cited card IDs,
promoted `retained_asset_ids`, portable/application asset links, and reuse of
completed checkpoints without new calls. Logs/XML and rendered examples were
captured under `/tmp/aya-r3-*`; no production data was used. Graphify AST refresh
and `git diff --check` pass. Runtime models, report implementation, production
services, PDF/Typst and independent/sealed quality gates remain unchanged.

## 2026-11-18 — R3 review corrections

- Publication uses async lock retries outside the synchronous short transaction;
  current-lease access, cancellation/deadline fencing, immutable staging and
  atomic answer/status events are preserved. Service callbacks may be awaitable.
- Structured interim sections share synthesis/rendering's canonical inventory,
  including merged question associations. Invalid list/object `subq_id` shapes
  become contract failures and labelled interim output on first run and replay.
- Existing JSON checkpoints now hold an active run accounting interval. The
  current lease and execution token fence reconciliation and counter updates.
  A new owner charges unfinished model/scheduler waits before rebuilding deadlines,
  once per run rather than per concurrent call. Restart downtime counts
  conservatively; orderly stops close intervals before normal idle time.
- Research/task gate: **660 passed, 0 failed** (139.14 s). Explicit 8→12 and
  large-inventory gate: **3 passed**; twelve reviewed sections, 31/40 lead calls
  (27 report), 7.53 s, requests 30,489 / 93,372 / 93,426 chars.
- Full backend: **2699 passed, 90 failed, 4 skipped, 2 errors** (274.73 s).
  Pre-change baseline: **2689 passed, the same 90 failures and 2 errors,
  4 skipped** (216.73 s). All 92 failure/error IDs match exactly; catalog/eval
  fixture availability and sandbox localhost permission remain prerequisites.
- Graphify AST refresh succeeded; no models, production data/services, PDF/Typst
  output or quality/rollout gates changed.

## 2026-11-18 — R3 runner integration (offline implementation)

- Runner uses `build_report` through the existing scheduled, pinned 9router lead
  callback. Durable answers include report status/reason, export paths, cited card
  IDs, promoted asset IDs and verification coverage; live delivery follows commit.
- Persisted policy reserves all 4/8/12 primary slots before collection, plus deep
  comparisons when funded. Default reservations: 8/17/31 calls and 330/705/1305 s
  at concurrency two. Finish stops collection and still synthesises; cancellation,
  lease loss and hard deadlines cannot publish. Section write/review pairs reserve
  together; completed checkpoints, including JSON null, never get fresh allowance.
- Question-led compact outlines, deterministic restoration, 24-card/65k section
  packets, concurrent primary sections before comparisons, and bounded deep
  overviews preserve support review. Quick/standard extracts carry exact reviewed
  titles/fingerprints. Prompts require source synthesis, comparisons, evaluation,
  research gaps and grounded `inference`/`proposal` experiment ideas.
- Staged immutable exports pass a current-lease/status/deadline fence under
  `BEGIN IMMEDIATE`; answer, terminal status and final research events commit
  together. Existing/orphaned revisions are hashed before the lock and rechecked;
  rejection removes staging. No PDF/Typst, model switch or production restart.
- Appendix independently registers every read/unreadable source, including
  uncited/zero-card/library entries, safe links, dates and honest unknown coverage.
  Interim reports prominently disclose incomplete synthesis/support review.
- Measured scripted eight-to-twelve run: twelve reviewed primary sections,
  31 total lead calls (27 report), 100 worker calls, 24 pages, 7.84 s wall usage;
  reservation remains 31. Complete request maxima: 30,489 chars for expansion,
  93,372 for 300 cards/80 sources, 93,432 for 341 cards/89 sources (<250,000).
  These measure bounded execution, not independent report quality.
- Validation: focused **650 passed, 0 failed** (150.52 s); full backend **2689 passed, 90 failed, 4 skipped, 2 errors** (227.74 s). Control: **2638 passed, the same 90 failures and 2 errors, 4 skipped**; all 92 failing/error IDs match. Fixtures isolate DB and assistant workspace;
  test connection guard rejects production database paths. Graphify was absent
  initially; AST-only refresh regenerated it without model/API calls.
- Rollout gates remain public development research, independent content review
  and separately authorised sealed evaluation. Cleanup's explicit consumption of
  retained asset IDs remains outside this file-limited integration packet (the
  existing cleanup still recognises renderer-owned asset links).

The historical implementation boundary below predates this integration.


## Scope and safety

The user approved full-text reading followed by readable synthesis + verification,
and asked Codex to continue while Claude is quota-limited. The approved output
contract is `docs/plans/agent/08-RESEARCH-REPORT-CONTRACT.md`.

RAG v1 acceptance remains closed. Do not reopen it, migrate the production
library, start/restart the production worker, or open the sealed research suite
as part of this packet. The backend on :7777 was checked: it has no auto-reload.
No source/runtime model defaults were changed.

## Historical implementation boundary (2026-11-14)

The new R3 core is implemented and tested, **but not yet wired into the runner**:

- `agents/research_synthesis.py`: question-led outline, section writing, structured
  comparisons, separate support review and reviewed overview. Unknown citations,
  unsupported numeric literals and generated-only measurements fail closed.
  Number membership is only a lint; support review checks owner/conditions/units.
- `agents/research_report_render.py`: renderer-owned citations, escaped model prose,
  source/coverage warnings, inference/proposal labels and evidence-to-claim links.
- `services/research_report_state.py`: durable model-result checkpoints, including
  stored JSON null; policy/input fingerprints prevent incompatible cache reuse.
- `services/research_report_files.py`: atomic report/evidence/image exports with
  hashes and provenance. Immutable per-task revision snapshots allow a later
  completed report without overwriting an earlier partial report.
- `services/research_reporting.py`: retained-card → reviewed-report → export service.
  API image links and portable Markdown asset links use their respective roots.
- `services/research_report_budget.py`: synthesis call/time reservation **inside**
  existing budgets. The runner does not consume this policy yet.

Independent core reviews found citation-reference override, context-destructive
deduplication, malformed JSON handling, case-sensitive-unit deduplication, partial
export resume and nullable-checkpoint issues. Fixes have regression tests. This
is code review, **not** independent evaluation of real report quality.

## Validation and current stop (quota)

- R3 core tests: **69 passed** (offline, isolated DB/workspace).
- Earlier combined focused regression: **290 passed**, before the last nine
  core tests were added.
- Full main suite: **2480 passed, 90 failed, 4 skipped, 2 errors**. A control run
  excluding only the 69 new tests reproduced **2411 passed, the same 90 failures,
  4 skips and 2 errors**, with tracked product code unchanged. Missing deleted
  corpora/catalog data and sandbox loopback restrictions remain; do not report
  a green full suite. The old handoff's “22 data failures” count understated the
  currently collected parametrized failures.
- Full-text required gate: **319 passed**, confirmed in the harness test log.
  Executor also reports **126 affected tests passed**; do not treat summing runs
  as an independent quality benchmark.
- The full-text pipeline stopped before a completed reviewer verdict:
  `QuotaExhausted: all Codex accounts cooling down until 2026-11-14 20:56:09`
  (local KST). No alternate-model/vendor fallback was used. Do not start another
  model/reviewer to bypass this stop; resume when the user/account allows it.
- No production restart, merge, push, sealed run or new live report in this packet.

## Full-text packet still in its isolated harness branch

- Run: `.agent-harness/state/runs/research-fulltext-codex/`.
- Worktree: `.agent-harness/state/wt/research-fulltext-codex`.
- Branch: `harness/research-fulltext-codex`, based on `8fb7ed33`.
- First implementation commit: `0dc4af60`; worktree was clean after that commit.
- Executor completed; the pipeline process exited with the quota exception above.
  `run.json` still says `planning` (stale), and no successful final `report.md`
  was written. Use `execute.r1.md`, `tests.r1.log` and the process result rather
  than trusting that stale status. Do not restart the completed executor blindly.
- Process-local harness overrides disable data/.env/node_modules symlinks,
  cross-model/vendor fallback, automatic merge, push and deployment.
- Preserve the existing manually exported `data/research/<task>/report.md` files.
  A terminal scratch sweep must not erase these exports. Verify this explicitly
  against the full-text finalizer before running a new production worker.

### Head-review findings still unresolved in the branch

1. `remove_scratch()` recursively deletes the whole run directory. The existing
   preservation test places report.md outside it, so it does **not** protect the
   two manual exports currently inside `data/research/<task>/report.md`. Add that
   exact regression and separate/delete only owned caches before any rollout.
2. Verbatim quote matching case-folds text. This can accept a wrong-case unit
   such as mW against native MW. Preserve case in proof matching (not retrieval
   normalization) and test both rejection and correct controls.
3. `TaskWorker.tick()` sweeps all terminal research every tick; finalise has no
   durable completed-cleanup marker. Avoid repeated DB work and preserve replay
   of incomplete image-promotion journals.

The core reviewer findings were fixed with paired tests but have not received a
new independent approval after the last fixes. Do not call this packet released.

## Historical remaining integration and acceptance (2026-11-14)

1. Complete/review the full-text packet and its isolated tests before merge.
2. Attach the R3 service to a pinned, scheduled lead callback with the reserved
   call/time allowance, hard wall deadline, task/lease checks and quota handling.
   `finish` means synthesize now; cancellation/lease loss must not publish stale work.
3. Persist output status, immutable export paths and retained asset IDs in the
   durable task result. Cleanup must use those IDs, not guess them from prose.
4. Update scripted runner clients for new roles and isolate their assistant
   workspace under tmp_path; never let unit tests export into ~/Aya.
5. Run bounded public dev research and independent content review, then the
   separately gated sealed evaluation. Passing unit tests is not a quality score.

No new real research report or production deployment is claimed by this checkpoint.
