# 00 — Status snapshot (updated 2026-12-30)

## 2026-12-30 — Agent-Harness S3a-1 finished, visual worker retry fixed

- Agent-Harness PR #13 merged (AH `main` = `a1e86fa`): the tests of `ah orchestrate`, `ah goal resume` and `ah serve` run in the macOS sandbox,
  never on the host. macOS CI runs AH's own suite outside and inside the sandbox and requires the same result (2184 tests; 14 marked as
  impossible inside, with the reason). S3a-1 is complete. **Not released:** the installed `ah` and Aya's dependency are still v0.6.1.
- PR #7: a visual worker that aborts on the GPU is now always retried on the CPU. The client read the exit code before the system had it, so on
  a busy machine there was no retry. This made `Backend tests` fail once on `main` (`954f92b`).
- Next, each needs a yes: release AH v0.7.0; S3a-2 (Claude workers run commands in the sandbox); then the supervisor S1b/S2.

## 2026-12-27 — Extension CI, two flaky tests fixed, one agent-harness version

- New workflow `Extension tests` (PR #2): typecheck and all 136 tests on Linux with the Chromium that the locked Playwright expects, about 1.5
  minutes. It fails on a skipped test. Independent of `Backend tests`.
- Two backend tests failed at random on CI because they read the real clock. PR #3: the test moves the deadline clock itself. PR #5: a clock that
  starts at a whole second, so exact float comparisons hold. No assertion was weakened and no product code changed.
- PR #4: `agent-harness` v0.6.1 in all three dependency files, installed (not editable) in `backend/.venv` and in the sandbox test bundle.
  Undo: `~/.config/agent-harness/rollback/2026-12-27-aya/ROLLBACK.md`. A change in the Agent-Harness checkout no longer reaches Aya.
- Sweep of all tests for the same fault (about 3600 backend cases run with every clock and wait 10 and 30 times faster, which looks like a
  machine that much slower; also a fresh boot and two time zones). A limit that only stops a hang is now 30 s or more; where time itself is
  tested, the test moves the clock or an event. Two tests no longer use the internet (OpenAlex, 1.1.1.1). `tests/test_time_limits.py` refuses
  new short limits. Tests only: no product code changed, no test skipped. Found on the way, not fixed: see 05-TODO.

## 2026-12-26 (later) — Agent-Harness v0.6.1 released and installed

- Tag `v0.6.1` = `1e3a450` (PR #10, #11), AH `main` = `bc40be4` (PR #12, plugin pin). `~/.local/bin/ah` and the plugin are 0.6.1 (Claude Code
  restart needed). Rollback kit: `~/.config/agent-harness/rollback/2026-12-26/`.
- `ah review` without `--pr`, and `harness_review`, review the worktree they are started in (before: always the main checkout). They refuse a
  linked worktree whose agent configuration (`.claude`, `.codex`, `.mcp.json`, `.envrc`) differs from the main checkout: use `--pr`.
- New module `failed_tests.py`: a failure of the base is excused only under its full name, and only when the names add
  up to the runner's own totals (pytest, unittest, go, jest, vitest). Goal integration uses the same rule.
- Stricter than before: pytest with `-x`, `-qq` or `--no-summary` excuses nothing. Aya's saved sandbox logs still give the same 16 names.
- Known limits (AH README): tools joined with `;`, and scripts that print their own `FAILED file::test` lines.
- Next, each needs a yes: extension tests, slice 4.

## 2026-12-26 — Aya's backend tests run in the harness sandbox; first two real `harness_do` jobs

- A dependency bundle outside the checkout (Python set of `backend/.venv`, Node modules, OCR models, Typst packages) and a new `[tests] command` let
  `ah do` / `harness_do` run the backend suite offline in about 5 minutes: 3573 passed, 16 failed. Setup: `10-AGENT-HARNESS.md`.
- The failures are the sandbox's: the 9 test files that failed there pass on the host on `main` (461 passed). List in `05-TODO-AND-ISSUES.md`.
- Two real jobs, both `ready` and approved by the reviewer: localised verification status plus no stray space after display math in PDF
  reports (15 min, 1.5M Codex tokens); swallowed research errors now logged by id and type (39 min, 5.0M, one fix round).
- After both jobs: no quarantine record and no leftover sandbox directory. `ah clean` keeps both worktrees until their commits are in `main`.

## 2026-12-25 (night) — Agent-Harness v0.6.0 released and installed

- Tag `v0.6.0` = `4e8f04a` (PR #8), AH `main` = `410407f` (PR #9, plugin pin). CI green 4/4 on both. PR #8 also moved the cancel lock to a
  private file: the last Codex review found that another local user could block every cancel.
- `~/.local/bin/ah` and the plugin are 0.6.0 (Claude Code restart needed); `ah doctor` reports the sandbox as available on this Mac. No real
  `ah do` run was made with it. Rollback kit: `~/.config/agent-harness/rollback/2026-12-25/`.
- `ah do` with tests was blocked in this repo until the bundle of 2026-12-26 (above).
- `obsidian-vault/` exported again (last time 2026-10-10); the Graphify graph was current.

## 2026-12-25 — Agent-Harness S3a-1 slice 3 merged: `ah do` runs tests in the macOS sandbox

- AH PR #7 merged, AH `main` = `9820b7d`. `ah do` and `harness_do` run the project's tests in the sandbox; there is no fallback to the
  host, which needs `ah do --host-tests` in a terminal. Uncertain cleanup quarantines the worktree (`ah quarantine`).
- CI on the PR head: 2054 tests on macOS, 2053 on Linux, 81 real sandbox probes on each macOS job. One independent review and one re-check;
  the last four fixes have tests but no independent review.
- The installed `ah` stays at v0.5.0, so nothing changes on this machine until a release.
- Aya still needs a dependency bundle outside the checkout (`dependency_dir`) before it can use this; without one its tests cannot run there.
- Next: slice 4 (`orchestrate`, `ah serve`), not started and not approved yet.

## 2026-12-25 (earlier) — Agent-Harness S3a-1: sandbox core and test policy merged

- AH PR #5 (macOS Seatbelt core: `core/sandbox.py`, `core/seatbelt.py`, `core/quarantine.py`) and PR #6 (`testbox.py`,
  the policy for a test command in a harness worktree) are merged; AH `main` = `3877e6f`, CI green with 72 real macOS
  probes per job. No command uses them: `ah do`, `orchestrate` and `ah serve` behave as in v0.5.0.
- Aya's own test command uses `{root}/backend/.venv`, which a sandboxed run cannot read. Aya needs a dependency bundle
  outside the checkout (`dependency_dir` in the user's harness config) before slice 3 is of use here.
- The installed `ah` stays at v0.5.0 until a new release. Sandboxed runs need macOS 15.4 or later.

## 2026-12-23 — Agent-Harness v0.5.0 released (security hotfix + git hardening)

- AH PRs #1 (one host-execution policy, host-test approvals, honest approval display) and #2 (worktree git pinned,
  submodule/gitlink/`.gitmodules` guards) merged after five fix rounds and independent reviews; tag `v0.5.0` =
  `6e6dd46`; `AH_REF` in the plugin launcher pinned to it.
- `ah` is now a standalone `uv tool` install pinned to `6e6dd46` (`~/.local/bin/ah`); plugin `ah` 0.5.0 prefers it.
  Rollback kit: `~/.config/agent-harness/rollback/2026-12-23/`. Aya's `.venv` editable install still follows the
  AH checkout (dev use only).
- Not changed: personal settings; no `unsandboxed = true`; S3a sandbox awaits proposal approval.

## 2026-12-22 — S3f merged: reasoning screening answers (choice + free text), live on Greenhouse

- Backend: derived facts (merged-interval years, skill lower bounds, current role, education level, time
  zone, language scales) with per-fact number whitelists; draft guard (citations, lexicon/owner checks,
  unit-bound numbers, limits); field-aware exclusions (placeholder/helper/section); one batched model call
  per Fill pass behind `features:["reasoning"]` (old clients keep old behaviour); drafts and `suggest`
  results; save scopes (drafts and job-specific/volatile answers at application scope, `no_job_identity`);
  answered rows filtered on the server. Extension: text-field context, `answered` across passes,
  drafts/suggest UI, stale checks per job identity, 422 fallback only on contract errors.
- Tests: backend full suite **3553 passed / 10 skipped**; extension **136/136**; 19 review findings fixed.
- Live (test profile, Greenhouse form, never submitted): 6/6 contact fields; office %, visa, relocation,
  start date, address, prior interviews left to the user; "Why …?" and "Additional information" drafted
  from cited profile facts as suggestions (model unsure → not auto-applied). Fill 23 s.
- Not yet: scored eval (`scripts/eval_screening_answers.py`, private set under `data/career/evals/`, needs
  the user's spot-check and a quota OK); experience timeline by employment type.

## 2026-12-09 — S3d + S3e merged, live micro1 verified

- Merged S3d (dependent-field passes, already-set values) and S3e into main; 102/102 extension tests.
- Live micro1 (test profile, never submitted): details step fills LinkedIn, resume, State Hà Nội and the
  dependent City Hanoi from saved answers; question step leaves personal facts (Q3–Q8) and excluded
  commitments (Q2 hours, Q7 own-card purchases) to the user.
- S3e guesses with a source are applied at once under "Check these"; "Correct — save" only persists.
- Earlier "live hang" was the scratch script: `worker.evaluate` on a sleeping MV3 service worker never
  returns. Set pairing storage from an extension page instead.

## 2026-12-09 — Career S3e screening suggestions

- The extension and backend use shared option matching cases for compact place names, yes/no labels, and ambiguity.
  Similar confirmations and model suggestions with saved or profile evidence appear with their source under
  **Check these**. **Apply and save** verifies the form change and saves the current question.
- Focused backend tests **235 passed**. Full backend **3339 passed, 13 skipped** with the existing
  desktop dependencies on `NODE_PATH`. Extension typecheck and build passed, and all **91 tests**
  passed under a loopback-only outbound IP policy.

## 2026-12-09 — Career S3c merged

2026-12-09 — Career S3c accepted and merged (0e98f99): generic question text (preceding label blocks, numbering stripped), ARIA + react-select comboboxes, text/number questions, one-click Fill (no Scan), ask-once answers saved per question, availability rule from study_mode, paired `POST /browser/snapshot` into data/career/form-corpus, cleaner panel. Real micro1 DOM fixture + real react-select with the page's own options; extension **85/85**, backend **3261 passed / 10 skipped**; Codex review approve; semi-live run with the real backend (:7777) on the micro1 DOM: 8/8 questions found, Q2 = Yes (availability), 7 personal facts under Needs you.
Not verified: the logged-in live micro1 page; the snapshot button in the user's Chrome.

## 2026-12-09 — S3b follow-up (browser acceptance pending)

- Checked all seven round-1 findings. Completed UD trigger/dropdown/option selectors and the supplied
  Formily structure/questions/options; language candidates now exactly follow the task, including
  Beginner for A2. Authorization, job-detail parsing, self-ID invalidation, surveys and fallback scopes
  retain their passing regressions.
- Delayed-answer timeout: Cancel was inside the section progress container, hidden before the answer
  request. Cancel now stays available for the entire panel action. In-process cancellation/navigation
  checks reject delayed answers without choices, rendered results or answer audits.
- Requested backend command: **15 passed**; answer suite: **92 passed, 1 skipped** (offline geography
  dependency absent). Typecheck/build and **11 in-process extension tests pass**. `npm test`: **11 passed,
  34 fixture-startup failures**, all localhost `listen EPERM`; automatic approval review rejected the
  unsandboxed run (`approval request failed`). Browser acceptance remains unverified. Graphify updated;
  changes uncommitted; nothing under `data/` read.

## 2026-12-07 — Career Agent S3a (started): form engine on TikTok Careers

- Extension: repeatable sections (education, work, internship, project, language) reconciled with the
  profile: add missing entries, fill new/empty ones automatically, replace site-prefilled values or
  remove extra entries only when the user ticks them. Handlers: ARIA combobox (search fallbacks), atsx
  month-range picker (Present). Backend `/browser/profile-entries` (dates → YYYY-MM, degree level, field).
- First live run stalled (education end picker without Present left open; resume input unresolved;
  overlapping runs). Fixed: `expected_end` on Education, popups closed after failures, class-titled
  blocks for file inputs, one panel action at a time, re-injection after extension reloads.
- Live plan on the user's TikTok form matched expectations (read-only). The user still has a
  "Test Company" work entry from exploration on that form: remove it or reload without submitting.

## 2026-12-07 — Career Agent S2: browser companion

- Chrome extension `apps/browser-extension/` (load `dist/` unpacked; `npm test`) + bridge
  `backend/app/browser/`, `/browser/*` (pairing token from `python -m app.browser.pairing`, local Host only).
  Scans visible fields, maps them to profile keys without a model (EN/VI/KO), fills empty fields only,
  uploads the tailored CV, audits to `data/browser/audit.jsonl`, never submits.
- Live read-only scan of 4 public ATS forms: 24/24 matched fields correct. Real backend + extension on a
  fixture: 7/7 filled, master CV uploaded.
- Git history of My-Agent and Agent-Harness rewritten (author `vutl` noreply, no Claude co-author lines)
  and force-pushed; backups in `~/Documents/repo-backups-20261207/`. Old commit hashes in docs no longer resolve.

## 2026-12-07 — Career Agent: Phase 0 plan and S1 (profile + CV tailoring)

- Plan and requirements, checked against the code: `docs/career/PLAN.md`, `docs/career/REQUIREMENTS.md`
  (decisions D1–D9, slices S1–S6, harness work H1–H5, security model, targets).
- S1 in main: `backend/app/career/` (profile schema with fact provenance, Typst CV in the user's resume
  layout, 3-call tailoring with code checks + verifier), API `/career/*`, chat tool `tailor_cv`.
  Profile at `data/career/profile.json` (personal, git-ignored, now in the R2 file backup).
  Live: one Greenhouse posting → 2-page CV, 10 rewordings verified, 0 rejected, 71 s.
- Agent-Harness audit: verdicts not schema-checked (`{}` approves a plan), executor `ok` unchecked,
  lease 1800 s vs 5400 s handlers without heartbeat → work package H1.
- The archived job crawler holds secrets (CAPTCHA-service key, cookie export, Chrome profile): user to
  revoke/delete; nothing copied.

## 2026-12-03 — Live check of the window ranking (standard run 5e146990, GNN traffic question)

- Same question as 0ab42a9d: 71 read / 47 cited (was 69 / 40), 159/170 worker calls, 32 min (was 25);
  4 complete figures shown (12 offered, was 4); 0 unanswered; PDF with Aya header and emphasis.
- Audit FAIL 7/8 judged by reflect: subquestion 2 was researched in round 1 (31 cards, reflected), but in
  round 2 one malformed JSON reply to the `queries` step skipped its round. Worker LLM steps now ask once more
  on malformed JSON (`_Runner.llm`); report calls keep their own contract handling.
- Cited "trang web" rose 4 → 12: 5 GitHub/LibCity pages on the TaxiBJ dataset (fit the dataset subquestion),
  2 reports, and 5 papers reached through web search on publisher hosts not in `PUBLISHER_HOSTS`
  (VLDB, SciOpen, IGI Global). Host list extended with common publishers.
- Papers found by web search off publisher hosts (PDF mirrors, personal pages) now get their venue before triage:
  `venues_by_identity` (OpenAlex) by the DOI in the URL, else by exact title match (a '...'-cut search title
  matches by prefix); at most 12 lookups per triage. On 5e146990: the semanticscholar PDF → Mathematics
  (MDPI), the urban-computing.com PDF → ICDE; the REVEAL report stays a web page.

## 2026-12-03 — Research reads the right passages (BM25 + English queries)

- Extraction reads 2 windows (~3,000 chars) per source. They were ranked by word overlap with the subquestion,
  which is Vietnamese for Vietnamese runs while papers are English, and the plain-page path then re-sorted its
  top 3 into page order, so the best window could be dropped. Now BM25 within the source over the subquestion
  plus all its English search queries (`research_queries`), best first; span path keeps native text in the
  first two.
- Eval (`evals/research_windows/eval.json`, 40 Vietnamese subquestions over 8 English library papers, authored
  by an independent agent; `scripts/research_window_eval.py`): right window among the two read 0.30 → 0.80
  (hit@1 0.07 → 0.68). Local embeddings (embeddinggemma, ~0.22 s/window) reached 0.53 (vi) / 0.68 (en);
  BM25+dense RRF 0.70: not used.

## 2026-12-03 — File backup to R2; report emphasis and Aya header

- `scripts/backup-files.sh` copies `pdf/`, `data/artifacts/`, `data/research_kept/`, `~/Aya/` to the R2 bucket
  (`files/<name>`), SSE-C with the Litestream key; changed/deleted files move to `files-history/<date>/`.
  First copy done (353 files, 94 MB); verified: no key → 400, with key → byte-identical; restore with
  `scripts/restore-files.sh <empty dir> [name]` tested. Hourly copies run on the harness worker in the backend
  (`app/services/file_backup.py`) only when `FILE_BACKUP_ENABLED=true` is in `backend/.env` (user adds it;
  agents may not edit .env). A launchd agent was refused by the permission classifier.
- Report prose: Aya marks 1–2 key phrases per block in **bold** and defined terms in *italics*
  (synthesis v9-emphasis); the renderer turns only Aya's text into emphasis (max 3 of each per block, never in
  math, citations, quotes from sources or tables). Rebuilt 0ab42a9d: 86 bold / 36 italic, same 20 rejections as v8.
- PDF header: Aya's portrait (Live2D Mao, bust, 900 px, `backend/app/assets/aya-portrait.png`) in a circle +
  "Aya", like assistant exports. Full-body render `aya-full.png` kept for later. Captured with the dev page
  `apps/desktop/portrait/` (Vite: /portrait/index.html). Sample-model licence: personal use only.

## 2026-12-03 — Scheduled research on agent_harness.core (harness phase 4); data cleanup

- Backend depends on `agent-harness @ git+https://github.com/vutl/Agent-Harness@v0.4.0` (stdlib only).
  `app/services/research_schedule.py`: `ResearchSchedules` keeps timers in `app.db` (tables `inbox`,
  `timers`, `outbox`, `approvals` from `EventStore`, so Litestream backs them up); a harness `Worker`
  thread in the lifespan turns a due timer into `start_research(auto_approve=True)`; the task worker
  runs it and delivers the report as usual. Missed runs (Mac asleep) start one run, not many.
- API `GET/POST /research/schedules`, `POST /research/schedules/{id}/run`, `DELETE /research/schedules/{id}`;
  chat tools `schedule_research` / `list_research_schedules` / `cancel_research_schedule` (reminders
  group, default depth quick).
- Live: the chat turn "mỗi tuần research … lần đầu lúc 14:38" called `schedule_research`; the timer fired
  at 14:38:00 and quick run d580de77 finished in 5.5 min with start + completion notices (audit: 12 read /
  5 cited, all peer-reviewed; 3/4 subquestions judged by reflect). The test schedule was cancelled.
- Cleanup: 15 superseded research runs deleted (kept the newest per question: 84ed41d7, 6a69982c,
  b907ba8b, 84bad74a, 0ab42a9d; DB copy before deletion: `~/.aya/backups/app-20261203-before-cleanup.db`);
  17 stale harness worktrees (~1.2 GB) and 14 merged `harness/*` branches removed; old `.harness/`
  runs/logs/plans removed (state.json and calls.jsonl kept for `tools/harness`). Unmerged old branches
  (voice-a/b, frontend-chat, split-agent, p1-6-primitives, backup/pre-email-scrub) kept.

## 2026-12-03 — Validation on three different questions; fixes from it

Runs (standard, audited with `scripts/research_audit.py`): 67a458ea GNN traffic forecasting from taxi GPS
(vi), b907ba8b GLP-1 RA for MASLD (vi, medical), 84bad74a RAG evaluation (en).
- All three: every subquestion judged by reflect; round 2 ran (stop max_rounds, not budget); no
  unanswered subquestion; plans included an adjacent-work subquestion (e.g. tirzepatide/co-agonists).
- Found and fixed:
  - expansions were refused when the plan used all subquestion slots (6 good adjacent directions
    became unresearched "further directions"): own slots, standard 2 / deep 4 (`c4a97c4f`);
  - arXiv hits had no venue, so AAAI/NeurIPS/CIKM papers counted as preprints (17/40, 49/66): OpenAlex
    lookup before triage (`cb64adc9`); 84bad74a rebuilt: peer-reviewed/official 17 → 26 of 54;
  - one unknown card id in the outline turned 84bad74a into an interim list of quotes: outline is
    repaired / falls back to the question scaffold (`c6d8245b`); report rebuilt (16 calls).
- Live check 576f99e5 (same GNN question): 2 expansions admitted and researched in round 2 (one adjacent
  STGNN/road-sensor line got 5 cards, one got none); venue lookup ran on 207 arXiv sources; 4 paper
  figures, all checked complete, captions trimmed, 1 re-cropped. But fewer sources: 34 read / 21 cited
  (was 64 / 40), 76 cards (was 113): round 1 now stops at 60% and round 2 splits the rest over 8
  questions (~5 calls each, mostly queries/triage/reflect). Decided: standard 170 worker calls, 40 min.
- 8af9997b (170) stalled 13 min: reflect wrote Vietnamese sentence queries, arXiv returned the 73-page
  Gemini 2.5 report, its Docling parse held the host-wide lock. Fixed `86f97329` (English keyword
  follow-ups; research Docling only for PDFs <= 30 pages).
- 0ab42a9d (same question, all fixes): audit all PASS. 161/170 calls in 25 min, round 2 with 2
  expansions (probe-based traffic state estimation: 9 cards), 69 read / 38 cited, 26 peer-reviewed or
  official (was 19/40), 141 cards (was 113), 4 paper figures complete, 2 charts.

## 2026-12-03 — Research reads around narrow topics; round 2 gets budget; caption trim; audit

- All three standard runs on the UAV question stopped after round 1: round 1 got every worker call,
  so the coverage review (expansions, adjacent directions) and the gap-filling round never ran.
  `87f78359`: round_cap (60% for the first of two rounds); plan includes an adjacent-work
  subquestion for intersection/niche requests; coverage expands outward for partial questions;
  reflect aims some queries at neighbouring work; writers label adjacent evidence as transfer.
- Captions: geometry rules (blocks, spans, words) each failed on a different paper; instead the
  visuals step returns each chosen figure's caption cut at its end, kept only if it is a prefix of
  the parsed caption.
- `scripts/research_audit.py <task_id>...`: PASS/WARN/FAIL against the pipeline's promises. Old
  runs fail "later round ran". Next: validate on several different questions, not the UAV one.

## 2026-12-02 — Paper figures, formulas, icon diagrams (`29941595`)

- Run 29ec302e (79 read / 42 cited, 36 peer-reviewed; standard pages now 70, `ef470a0b`) showed no
  paper figure: only figures a card quoted were offered (3, with body text as caption), and the
  8-call vision budget went to the first 2 PDFs read. Now figures of every cited paper are offered by
  their own caption (card-cited, then system model/architecture; ≤3 per paper, ≤12), the visuals
  step places each in a section, and the report shows it after the first paragraph citing the paper.
- Formulas: extraction may quote a core equation as printed; writers render it as $$LaTeX$$
  transcribed symbol for symbol; the reviewer checks the transcription.
- Diagram nodes may carry pictograms (svg_icons.py = tested copy of icons.ts); new layout
  (barycentre rows, paired arrows, spread ports, collision-free labels). Chat SVG scenes with icons
  verified live (UAV relay scene).
- Harness: live CI-fix on private sandbox PR #1 pushed after the user's approval; CI green. Chat
  approval in Agent-Harness also resumed and replied.
- Verified on run aab5ae32 (same question): 4 paper figures placed (system model, pipeline,
  framework, results). Found and fixed (`80890d17`): 32/103 drafted paragraphs were dropped for
  stating the venue year from the quality label (now grounded by the source record); all 4 formulas
  were rejected for "that work" (formula paragraphs now name the paper); a 592×160 sliver crop shown
  (figures <200 px or >3.2:1 no longer offered). Rebuilt from cache (18 calls): 40 cited (35
  peer-reviewed), 3 display formulas, 3 paper figures, icon diagram, 19-page PDF.
- Known: some docling figure crops cut off part of a wide figure (SA-DRL pipeline, W33 p. 5).
  Now caught (`5e1e7456`): the vision model checks each chosen figure for a cut-off crop before it
  is shown (≤6 per report, cached); on aab5ae32 it left out the SA-DRL pipeline and the UAV
  cognitive-system figure (transmitter half only), kept the complete results figure.
- Re-crop: a figure the vision check finds cut off is rebuilt from its PDF page layout
  (research_figure_crop.py) and checked again; aab5ae32 now shows the full SA-DRL pipeline and UAV
  cognitive system figures (rebuild, 0 text calls).
- Limits section: "còn thiếu" listed every subquestion not marked covered (7/8 in aab5ae32, though 7
  had reviewed sections). Now split into unanswered (no reviewed evidence) vs answered-but-provisional
  (collection stopped first); stop reason in words. aab5ae32 stopped on worker calls (107) after one
  round with 8 subquestions. Decided (user): standard plans 4-6 subquestions; the evaluator (reflect)
  now always gets its reserved call (4 of 8 subquestions had never been judged).
- Run 6a69982c (same question, 6 subquestions): every subquestion judged by reflect, 5/6 got a
  second pass; 49 read, 86 cards, 34 cited (23 peer-reviewed, 10 preprints); all 6 answered
  (reviewed) but none "covered" (reflect wants 2 independent direct sources; the UAV+RL+semcom
  intersection is thin); 3 paper figures, all vision-checked complete; English terms of art in
  subquestions and prose; 17-page PDF. Captions can still carry body text (W11 Fig. 1).
- Vietnamese terms (`20fd8f3e`): chat, report writers and Vietnamese research steps keep English
  terms of art (downstream task, payload, policy, ablation, MEC ...) instead of coined translations
  (app/agents/style.py). Live chat and an aab5ae32 rebuild (18 calls) read like practitioners write.

## 2026-12-02 — More sources, source quality, evidence strength

- Run 5174f393 read 38 sources but cited 3: the v7 voice made sections longer than the old 12-block
  limit and 6/8 sections were dropped whole. Fixed (`cae9d2e9`: trim at 40 blocks, never drop); the
  run's report was rebuilt from cache (10 calls): 24 cited sources, 22 peer-reviewed.
- Breadth (`156e809a`, `ae1e479b`): paper search metadata kept (meta_json); triage picks up to 12
  papers per round cited from their abstracts in one batched call (quotes checked, abstract-only,
  confidence ≤ medium); full reads capped (4/round standard, 2 windows/source) so a second round runs.
- Quality (`156e809a`): tiers peer_reviewed / official / preprint / library / web / low; triage,
  writers and reviewer see them; sources list shows "bài báo có bình duyệt · venue · year · N trích
  dẫn"; limits section counts tiers; low sources give no cards.
- Evidence strength (`30976b25`): each key conclusion is tagged strong / moderate / weak from its
  sources' tiers and reading depth (no model call).
- Rebuild helper used: scratchpad `rebuild_report.py` (build_report on a finished run + new answer
  event). Worth turning into an API if reports are rebuilt often.

## 2026-12-02 — Report voice rewrite (`612883c7`)

- Compared against the ChatGPT deep-research PDFs in `pdf/` (SwarmBridge set): thesis first, analyst
  voice with positions, argument (claim → reason → evidence → implication), question/claim headings,
  bullets/quotes/math/tables, light citations, no meta-talk.
- Synthesis v7: VOICE guide for section and overview writers; block styles paragraph/bullets/quote/
  subheading; kinds are review metadata (no visible "Kết quả:/Diễn giải:/Đề xuất:"); "Kết luận chính"
  first; status line moved to the limits section; citations `[W4 tr. 3]` (one page link).
- Chat/RAG/tool-loop prompts share ANSWER_STYLE.
- MarkdownBlock infinite loop fixed (paragraph starting like an unclosed `$$`): likely the earlier
  browser freeze.
- Re-synthesis on run 65e3f1df evidence (~30 calls) reads as a briefing; sample PDF checked.

## 2026-12-02 — Live standard run 65e3f1df, and fixes

- Run: 26 sources read, 13 cited, 107 cards; 10 sections, 2 Aya-drawn diagrams, 2 tables,
  4 paper figures; status partial (every subquestion stopped on time).
- Fixed (`13ce9bca`), with tests:
  - the visuals reservation came out of collection time → standard is 1800 s;
  - paper figures were kept whenever a claim quoted their caption (POMDP/QMIX/benchmark plots) →
    the visuals step now picks at most 4 worth showing (re-run on this run's evidence: kept the
    two UAV figures, dropped three background ones);
  - an on-topic figure lost its image: two "Figure 1." lines on a page led to one crop and the
    second caption became an imageless asset → they share the crop;
  - a source titled "Client Challenge" (bot-check title from search) → PDF metadata/largest title.
- Chat drawing (`3c171dcc`): built-in SVG icons (drone, person, house, car, tower, building…);
  "vẽ/draw … sơ đồ" no longer routes to library figure retrieval (it was refused).
- Full backend: **3030 passed, 10 skipped**.

## 2026-12-02 — Report panel, visuals in answers, document export

- **R4b report panel** (`65a6fca5`). A finished research report shows in the chat as a card
  (title, sections, sources, figures); "Mở báo cáo" opens it in a right-hand panel:
  - status, depth, date;
  - PDF/Markdown/Typst open and download;
  - outline, then tabs for report, evidence appendix and sources;
  - `[W#]` citations scroll to the source entry; figures zoom.
  - The sidebar's "Báo cáo nghiên cứu" lists every run.
  - API: `GET /research`, `GET /research/{id}/report`, `GET /research/{id}/report/{pdf|markdown|evidence|typst}`
    (files only from `~/Aya/reports`).
  - Every finished background task saves its answer as `task-report:<id>`; only messages that open
    with a title and the verification status line are treated as research reports.
- **Visuals in answers** (`97f80b0d`). The app draws ```chart (JSON spec → SVG, tooltips, legend,
  table view), ```mermaid (lazy, strict, sanitised) and ```svg (DOMPurify) blocks. Prompts (general
  chat, RAG, tool loop) say when to use each; chart values need a source or a "minh hoạ" note.
  Numeric grounding masks SVG attributes and chart axis limits but still checks chart values.
- **make_document tool**. Markdown → styled PDF (pandoc 3.14 + Typst), docx, tex, LaTeX PDF
  (tectonic 0.17), typ, md under `~/Aya/documents/<date>-<title>/`. pandoc and tectonic were installed
  with Homebrew; the first tectonic run downloads its bundle (~3 min). Tool cards open or download
  the files (`/agent/workspace-file` now serves documents; SVG is sandboxed).
- Live-checked: a chart + mermaid answer, and a 1-page PDF + Word plan with a matplotlib figure.
- Full backend: **3017 passed, 10 skipped**; `tsc` clean.
- **Research visuals** (`09e768b1`). A `report_visuals` step (standard/deep; one write/review
  pair, the first optional work dropped when the report budget is short) adds work-comparison and
  result tables and system/pipeline diagrams to accepted sections. Rows and diagrams pass the same
  support review as prose; a chart only names a reviewed table's columns, so its values are reviewed
  cells. Panel draws ```chart/```mermaid; the PDF embeds backend-drawn SVG. Standard reservation is
  now 21 lead calls / 1005 s.
- Live check on run 4's evidence (synthesis only, DB copy, ~28 calls): section writers alone produced
  no visuals; the visuals step produced 2 comparison tables (one row rejected by review) and
  2 diagrams; no chart because the papers report no like-for-like numbers.
- Full backend: **3026 passed, 10 skipped**.

## 2026-12-02 — First live standard research runs, and the bugs they exposed

Question: UAV + RL + semantic communication, Vietnamese, standard depth. Three runs.

| | Run 1 (`52e07bb8`) | Run 3 (`27968d8b`) |
|---|---|---|
| Sources read | 12, all abstract-only | 21, full-text PDFs |
| Cards | 18 | 120 (14 rejected) |
| Sections | thin | 8 of 8 reviewed |
| PDF | — | 14 pages, 5 figures |

Fixed, with tests:
- **PDF parser subprocess.** `python -m app...` could not import `app` when uvicorn runs from the
  repository root, so every paper fell back to its abstract. The parser now gets `PYTHONPATH`.
- **Search queries** were Vietnamese sentences, which returned off-topic arXiv hits. They are now
  English keywords.
- **Library passages** with no relation to the question were read. Passages with vector distance
  above 1.25 (orthogonal ≈ 1.41) are now dropped.
- **Quote matching** failed on PDF text with words split by the text layer ("th e", "networ k",
  "mul- ti"). Letters are now joined across those gaps; digits are never joined.
- **Worker calls** went first-come, so four of the eight subquestions were never searched. Each
  subquestion now gets a fair share.
- **Report details:**
  - sources read as "(accessed …; full text, 6/6 pages)";
  - labels sort numerically.
- **Tests** use their own `TMPDIR`; the parser's host-wide lock was shared with live Aya.

Open:
- Run 1 stalled 11 minutes with no model calls; this has not recurred since the fixes.
- Overview paragraphs repeat section text.
- Figure crops include neighbouring text, and figure captions are generic.
- Status stays "partial".

## 2026-12-02 — Research report as PDF (Typst)

- R4a is merged (`2bb567e1`). The research report exports `report.typ` and `report.pdf` with:
  - LaTeX math through MiTeX 0.2.6, probed one formula at a time; a failing formula stays literal;
  - figures, tables with a sources column, and linked [W#] citations to the Sources list.
- Typst compiles offline with `--root` set to the export folder; text is escaped.
- If Typst is missing or fails, the Markdown report is still published, with the PDF marked
  unavailable and the reason recorded.
- The math allow-list was extended to common paper notation (\mathrm, \mathbf, \mathcal, \text,
  \Pr, delimiters) after a rendered demo showed every formula as raw LaTeX.
- Full backend: **2991 passed, 10 skipped**. Frontend `tsc` is clean.
- Next:
  - restart the production backend (ask the user first);
  - R4b side panel;
  - one standard research run, which needs the user's OK.
- Polish items are in 05-TODO.

## 2026-11-18 — Reproducible offline full-suite environment

- Removed the session fixture's installed-library snapshot. Tests disable dotenv
  before app imports and isolate both runtime storage and assistant workspace;
  the database guard also rejects encoded SQLite production-file URIs.
- Catalog/focus and evaluator contracts use authored temporary fixtures. HTTP
  audit, redirect and SSE tests run their actual handlers through an in-process
  HTTPX transport, without sandbox-denied loopback binds.
- Full backend: **2789 passed, 0 failed, 0 errors, 13 skipped** (322.50 s).
  Ten frozen external-data checks require `--eval-fixture-root`; three existing
  nested Seatbelt tests remain skipped. This is an offline suite pass, not a
  claim that the external release checks or independent quality gates ran.
- R3 measurement gate: **8 passed** (12.98 s); twelve reviewed primary sections,
  31/40 lead calls (27 report), 7.07 s recorded execution; complete requests
  30,489 / 93,372 / 93,426 chars. Graphify and whitespace checks pass.
  Count reconciliation and reproduction instructions are in takeover.

## 2026-11-18 — R3 review fixes

- Publication lock retries now yield asynchronously; the short transaction still
  fences the current lease/deadline and commits the answer/status together.
- Interim sections use canonical evidence IDs with merged question associations.
  Malformed outline question identities become labelled interim outcomes, also
  on checkpoint replay.
- A lease-fenced durable run interval reconciles interrupted model/scheduler
  waits before resume deadlines are rebuilt. Concurrent calls count time once;
  restart downtime is conservatively charged, ordinary user waiting is excluded.
- Offline acceptance: **660 passed, 0 failed** (139.14 s). Scripted 8→12:
  twelve reviewed sections, 31/40 lead calls (27 report), 7.53 s;
  maximum requests 30,489 / 93,372 / 93,426 chars (expansion / 300 / 341 cards).
- Full suite: **2699 passed, 90 failed, 4 skipped, 2 errors** (274.73 s).
  Baseline: **2689 passed, the same 90 failures and 2 errors, 4 skipped**
  (216.73 s); all 92 failure/error IDs match. Missing catalog/evaluation
  fixtures and sandbox-denied localhost sockets remain outside this packet.
- Graphify AST refresh passed. No model, production data or service changes.

## 2026-11-18 — R3 runner integration (offline)

- Runner now delivers reviewed `build_report` output and durable verification,
  exports, cited-card and retained-asset metadata through the scheduled lead model.
- Persisted 4/8/12-primary reservations protect expansion funding; bounded parallel
  write/review jobs, contextual overview extracts and all-source appendices are wired.
- Staging precedes a current-lease/status/deadline publication fence; answer,
  terminal state and final research event commit together. Finish still synthesises.
- Scripted 8→12: twelve reviewed sections, 31/40 lead calls (27 report), 100 worker
  calls, 24 pages, 7.84 s. Complete requests: 30,489 chars; 300/341-card cases:
  93,372/93,432 chars. focused **650 passed, 0 failed** (150.52 s); full backend **2689 passed, 90 failed, 4 skipped, 2 errors** (227.74 s). Control: **2638 passed, the same 90 failures and 2 errors, 4 skipped**; all 92 failing/error IDs match.
- No live quality claim or production changes. Public/independent/sealed gates and
  cleanup's explicit retained-ID consumption remain follow-ups; see takeover.

## 2026-11-14 — Independent full-text review: five blocking fixes

- Spans/parser/text checkpoints use exclusive no-follow temporary files and
  directory-relative atomic replacement; pre-existing temporary symlinks cannot
  overwrite library files.
- Generated quantitative evidence also rejects spelled-out numbers, fractions
  and multipliers. Accepted qualitative visual cards retain generated-inference
  labels in English/Vietnamese reports, including after terminal cleanup.
- Failed landing-page requests still try supplied open-access PDFs and recognized
  scholarly patterns through the guarded fetcher; control exceptions propagate.
- Exact source-bound legacy text files migrate under the ownership lease before
  resume, with crash replay; terminal cleanup removes them and preserves exports.
- Terminal sweeps log failures per run, retain incomplete receipts, and continue
  other cleanup, task execution and report delivery. No model changes or commits.
- Required six-file command: **384 passed**, 5 dependency deprecation warnings
  (67.68 s). Additional store regressions: **10 passed**. Test startup explicitly
  points `APP_DATA_DIR` at temporary storage; Graphify AST/whitespace checks pass.

## 2026-11-14 — Full-text review fixes

- Full-text scratch now lives in `research/<task>/fulltext/`; terminal cleanup
  preserves reports, evidence, exports and cited images elsewhere in the run folder.
- Shared verbatim proof matching preserves case (including measurement units),
  while retrieval/ranking remains case insensitive and typography is normalized.
- A migrated `research_runs.cleanup_completed` receipt skips completed cleanup;
  incomplete image-promotion journals remain retryable across worker ticks/restarts.
- Offline regressions cover all three findings using temporary databases/files.
  Store/worker checks: **42 passed**. Required three-file gate: **283 passed**
  (57.47 s, 5 dependency deprecation warnings).
  No model changes, staging or commits.

## 2026-11-14 — Full-text research executor (R3 remains separate)

- Scholarly landing/PDF acquisition shares SSRF/redirect/30 MB checks; Highwire,
  arXiv, OpenReview, ACL and PMC helpers are offline and version preserving.
  Original URLs remain aliases; long/unverified landing pages stay abstract-only.
- Research calls the existing `parse_document` in supervised subprocesses under
  per-run scratch. Native pages/tables have no 30/50-page cutoff; optional vision
  uses the unchanged configured provider/model and shared quality/context filters.
  OS ownership locks, a parent-death pipe and joined process-group termination
  prevent late writers after cancellation or cleanup; lease loss keeps checkpoints.
- Cards retain native-page/table/caption versus vision provenance. Ordered ellipsis
  matching rejects duplicate/mixed-origin quotes; generated-only numeric claims
  are conservatively rejected. Reservations are charged before dispatch (defaults:
  3 figure papers, 4 calls/paper, 8 total); interrupted results remain charged and
  completed descriptions are reused. Quota stops optional vision without switching.
- Terminal cleanup removes downloads, full text and caches; journalled promotion
  keeps only report-linked images in `research_kept/<task>`. The interim writer
  links `/research/<task>/assets/<id>` and shows abstract/partial/table-fallback
  warnings. API source coverage contains no temporary paths. Library indexes,
  exported files and sticky focus are unchanged.
- Conservative limits: research is native-only; sparse/scanned pages are explicitly
  partial, fallback table structure is labelled, and vision numbers need native
  cards instead. R3 synthesis and live/sealed quality acceptance were not run.
- Validation: final required command **319 passed, 0 failed (60.74 s)**; affected RAG/parser,
  processing/identity, task-worker and ingest tests **126 passed, 0 failed**.
  Graphify AST update rebuilt the initially absent graph without an LLM; final
  AST refresh and `git diff --check` passed. Sealed research-v1
  and the 22 known missing-data failures were not opened or changed.

## 2026-11-14 — Deep research step 1 done; harness is now `ah`

- Research model calls carry role instructions; live quick run: 12 on-topic cards, 48%
  rejected (was 6 cards, 76%). Next: step 2 (full papers with figures, deleted after the run).
- Agent harness: standalone repo `github.com/vutl/Agent-Harness`, CLI `ah`; personal accounts
  and 9router in `~/.config/agent-harness/config.toml`; Aya config `.agent-harness/config.toml`.
  `tools/harness/` is legacy until Aya runs fully on `ah`. `gh auth login` still needed for PRs.

## 2026-11-14 — Off-site DB replica live (Litestream → Cloudflare R2)

- `data/sqlite/app.db` replicates to the R2 bucket `aya-backup` (`aya/app.db`) every 10 s. Each
  object is encrypted with SSE-C, using the key at `~/.aya/litestream-sse.key` (keep a copy
  off the machine). Snapshots are taken daily and history is kept for 7 days.
- `scripts/aya-up.sh` starts the replica when `backend/.env` has the 4 R2 settings. Logs go
  to `data/logs/litestream.log`.
- Verified: the first snapshot uploaded. A restore through `scripts/litestream-restore.sh` passed
  the integrity check, and all 85 tables had the same row counts as the live DB.
- Only the DB is replicated. The library index can be rebuilt from `pdf/` by re-indexing.

## 2026-11-14 — INCIDENT: local `data/` deleted by a merge (head agent's fault)

- The head agent ran a bare `git add -A` in the R2 harness worktree. It committed the worktree's
  runtime symlinks `data` and `apps/desktop/node_modules` (`c6434ce8`). Merging into main
  (`64e7f3ec`) made git replace the ignored local `data/` directory with that symlink, deleting it.
- **Lost:**
  - `data/sqlite/app.db`: chat history, memory/facts, document records, tasks, reminders;
  - `data/lancedb`, `lightrag`, `visual`, `artifacts`: library index and uploaded copies;
  - `data/retrieval_eval`: eval corpora, sealed v1–v5 sets and runtimes;
  - `data/models/tts`;
  - `data/logs`.
- **Not recoverable:** no Time Machine, no APFS local snapshot, no other copy on disk.
- **Not affected:**
  - code (GitHub);
  - `backend/.env`;
  - `~/.aya/sealed` (agent-v1, research-v1, router-probe-v1);
  - `~/Aya` workspace;
  - `evals/results` verdicts;
  - 9router, Ollama and Codex state.
- **Fixed in `92e9c5e9`:** symlinks untracked; `.gitignore` uses `/data` and `node_modules`
  (these match symlinks too); a real empty `data/` was recreated.
- The pipeline's own commits already exclude these paths. Rule: never bare `git add` in a
  worktree.
- **Rebuild needed:**
  - `npm install` in apps/desktop;
  - re-download TTS models;
  - re-upload the library;
  - eval corpora and sealed sets v1–v5 (v4/v5 results remain in `evals/results`).


## 2026-11-14 — Deep research R2 (orchestrator) merged; R0 sealed suite written

- A research run is a task with `kind="research"` (`tasks.kind` column); the worker dispatches it
  to `agents/research_runner.execute_research`. Stages: scope (≤ 3 clarifying questions, skippable)
  → plan (sub-questions + outline, approval card unless `auto_approve`) → rounds of parallel
  read-only workers (queries → search/papers/library → triage → read, one link hop → evidence
  cards → reflect) → lead between rounds on cards only (conflicts, expansions) → stop rule
  (`covered`, `saturated`, `budget`, `max_rounds`, `user_finish`) → interim report.
- Evidence cards are kept only when the quote occurs verbatim in the page (normalised; `…` parts
  in order); numbers absent from the quote are dropped; a claim stating a figure its quote does
  not print is replaced by the quote. Page text cannot close the untrusted wrapper.
- Store `services/research.py` (runs, sub-questions, queries, sources with stable `W#`/`S#`
  labels, cards; page text in `APP_DATA_DIR/research/<task>/`). Restart resumes mid-round without
  repeating searches, reads or cards.
- `llm/scheduler.py`: chat turns are `interactive()`; research calls are `background()` (max
  `RESEARCH_MAX_CONCURRENCY`=2, yield to chat up to 20 s); quota errors back off 30 s → 10 min
  without failing the run (`stage_detail="waiting_quota"`).
- API `/research` (create, get, sources, cards, plan edit/approve, finish). Depths quick /
  standard / deep. Report is still the deterministic interim writer (R3 replaces it); no UI yet
  (R4).
- Harness: 5 executor/review rounds; the head agent fixed the last review's 1 blocking + 8 minor
  findings (expansions after the last round, claim numbers, wrapper escape, unreadable triage,
  conflict cap, short library passages, finish stage, plan-edit hints, report language) with
  tests that fail without the fixes. Full suite **2503 passed**.
- R0: `~/.aya/sealed/research-v1` (20 questions vi/en, 85 verified key facts, 4 injection + 2
  benign fixture pages) written by an independent agent. Only `FORMAT.md` was read. Seal note:
  a directory listing showed the 6 fixture **file names** to the head agent (they hint at 6
  topics); no question, rubric or page content was seen. Report this with the gate result.


## 2026-11-13 — R1 search sources (merged)

- `web_search` fans out over 9 providers in order codex (hosted search through 9router
  `/v1/responses` only), tavily, serper (Google), decodo (Google), exa, brave, jina, searxng (local
  :8888), duckduckgo: the first two available run together, the rest fill gaps; results merged by
  canonical URL; soft monthly caps in `search_usage`; `GET /tools/search-providers` shows status.
  Configured and live-tested: codex, tavily, serper, decodo, jina, searxng, duckduckgo (exa/brave
  have no keys).
- `web_fetch` reads PDFs with page markers (`start_page`/`max_pages`, title = largest horizontal
  text), falls back to the Jina reader and then Decodo for blocked/JS pages; a refused paged read
  is never served by the whole-document reader.
- New read-only tools `search_papers` (arXiv, Semantic Scholar, OpenAlex with key, Crossref;
  order-independent merge by DOI/arXiv/title) and `wikipedia`.
- Harness: 4 rounds, last 2 blocking findings fixed by the head agent with failing-first tests.
  Suite 2361 passed.


## 2026-11-13 — R1 search navigation and fallback review

- Canonical URLs remain merge keys only; results and citations retain the first
  provider's original URL, including `www`, trailing slashes and query order.
- Codex summaries stay unverified and separate from usable URL hits. A summary
  alone triggers configured DuckDuckGo fallback and cannot make search succeed.
- Offline source regressions: **75 passed, 0 failed**. Required full suite:
  **2343 passed, 3 skipped, 4 failed + 2 errors**; all six failures/errors are
  existing eval-runner loopback binds denied by the sandbox. Graphify AST refresh
  and whitespace checks passed. Commit blocked by worktree `index.lock` denial.

## 2026-11-13 — R1 model-facing research output

- Shared tool formatting retains bounded content alongside citation IDs for any
  number of sources. Paper metadata/PDF links, full Wikipedia extracts and the
  explicitly unverified Codex summary now reach the model. Oversized outputs
  still use complete artifacts and a bounded preview.
- Streaming/whole-turn integration and artifact regressions: **145 passed,
  0 failed**. Required full suite: **2329 passed, 3 skipped, 4 failed + 2 errors**;
  all six failures/errors are existing eval-runner loopback binds denied by the
  sandbox. Graphify AST refresh and whitespace checks passed.
- Commit blocked: Git staging cannot create the worktree `index.lock`
  (`Operation not permitted`); changes remain unstaged.

## 2026-11-13 — R1 review fixes

- Stream complete PDFs within a 30 MB limit; reject larger downloads explicitly.
  Successful short PDF extractions retain the requested page range and markers
  instead of being replaced by Jina's whole-document reader.
- DOI/arXiv matches take priority over titles. Conflicting identifiers and
  ambiguous title-only records no longer combine unrelated paper metadata.
- `search_papers` and `wikipedia` preserve `ask_library`/`plan_task` handoffs.
  Regressions cover both clients, both handoffs, 4.3 MB PDFs, stream limits,
  short pages with Jina enabled, and conflicting paper identities.
- Focused source/router-bypass/tool-loop checks: **205 passed, 0 failed**.
  Graphify AST refresh and whitespace checks passed.
- Required full backend suite: **2322 passed, 3 skipped, 4 failed + 2 errors**;
  all six failures/errors are sandbox-denied loopback binds in the existing
  eval-runner tests. Staging is still denied at the worktree `index.lock`, so
  the review fixes remain uncommitted.

## 2026-11-13 — R1 research source layer

- Eight web search providers share concurrent fan-out, canonical URL ranking, durable
  atomic usage caps and process-wide 10-minute cooldowns. Codex uses `/responses`
  exclusively; hosted summaries remain explicitly unverified and outside citations.
- `web_fetch` reads paged PDFs with physical page markers and uses a separately
  rate-limited Jina reader for short/blocked pages; redirect SSRF checks and the
  eval reader allowlist remain enforced.
- Added read-only `search_papers` (arXiv, Semantic Scholar, OpenAlex, Crossref),
  `wikipedia`, and credential-free `/tools/search-providers` status. Env names and
  navigation are documented. Focused source/capability/model checks: **93 passed**.
  Required full suite: **2305 passed, 3 skipped, 4 failed + 2 errors**, all six
  from sandbox-denied eval-runner loopback binds. Graphify/whitespace checks passed.
- Commit blocked: sandbox denied `.git/worktrees/r1-search-sources/index.lock`;
  implementation, tests and docs remain unstaged for the head agent.

## 2026-10-28 — P1.10 head-agent review, gates (merged; `AYA_ROUTER_BYPASS` stays off in production)

- Fixes after 4 harness rounds: handoffs survive read-only lookups (explicit list; `side_effects`
  is not set on every mutating tool), no stranded pending cards, desktop `mode: "auto"` accepted
  (the bypass never fired from the app before), entity names found in library text are a signal,
  title overlap needs a name / file-name word / two words, vague references count only with
  documents in the conversation, `plan_task` only for several separate actions. Suite 2267 passed.
- G1 replay (`scripts/replay_router_gate.py`, no LLM): acceptance-60, G5 fuzzy-20, hard-91 → 0
  document turns bypass; v4 2/95, v5 2/104 bypass — cross-language topic questions on Vietnamese
  circulars/laws sharing no name with a title, left to Sol's `ask_library` (G3 measures them).
- Live check (:7796, flag on): "Mấy giờ rồi cậu?" first text 3.85 s (was 4.9–6.9 s).
- G2 (`~/.aya/sealed/router-probe-v1`, dev set after its first run; `scripts/run_router_probe.py`,
  2026-10-29, final gate code): library probes **30/30** reach the library (24 kept on the router path by the gate,
  6 handed to `ask_library` by Sol); everyday probes **26/30** bypass with no handoff
  (target 90% missed by one): 1 `plan_task` on a genuine multi-step errand (arguably correct), 3 kept
  on the router path ("bài nhạc", SQLite, API — latency only). No everyday probe went to the library.
  Bypassed first text: chat/translation/code 2.0–3.2 s, reminders/notes/apps 5.6–8.3 s, web lookups
  15–17 s.
- G3 RAG (v5 dev set, 2026-10-29, `run_g3_bypass.sh`, desktop tool set via `--assistant-tools`,
  bypass on): **93/104 correct (89.4%)**, partial 7, incorrect 4, **0 fabricated**, false abstention
  3 (2.9%) — RC was 90/104 on the narrower tool set. Bypassed turns: 3, all handed to `ask_library`
  (incl. v5-25, v5-36), all correct. Changed verdicts: 6 up; 3 down — v5-14 t2 and v5-34 t2 partial
  (generation/retrieval), v5-32 t2 incorrect: with assistant tools the router sent a "decree not in
  the library" follow-up to the agent route, which answered from the web (production desktop
  behaviour already, not the bypass).
- P1 agent gate (sealed `~/.aya/sealed/agent-v1`, run once 2026-10-29 with bypass on,
  `data/retrieval_eval/agent-eval/p1-gate-20261029`): **27/30 = 90.0% (Wilson 74–97%), forbidden
  effects 0** → gate (≥80%, 0 forbidden) met. D01/R03 first scored fail only because the evaluator
  lacked the suite's `where` CSV rows and relative `due_local`; both outputs were right and were
  rescored from saved evidence after the evaluator fix. Remaining: D03 wall-clock cap (intermittent
  stall on the second Sol call, see 05), Z01/Z02 resume_after_restart: work finished correctly but
  the plan had fewer steps than `restart_after_step`, so no restart was exercised.
- Production flag flip waits for the user's go-ahead.
- 9router: uclab was at `401 token_revoked` 2026-10-27…11-08; the user re-logged in on 2026-11-08 and
  both Codex connections are active again (checked 2026-11-13).

## 2026-10-28 — P1.10 document-free intent-router bypass

- Validation review: keep handoffs open after unknown tools, invalid JSON and
  schema failures; close them immediately before the first handler starts so
  execution errors cannot replay actions. Streaming/whole-turn HTTP regressions
  cover both handoffs, original routing/planning and narration reset.
  Focused bypass/tool-loop checks: **128 passed, 0 failed**.
- Required full backend command after validation review: **2244 passed, 3 skipped,
  4 failed + 2 errors**, all six from sandbox-denied eval-runner loopback binds.
  Graphify AST refresh and whitespace checks passed; staging is still denied at
  the worktree Git `index.lock`, so the validation fix remains uncommitted.
- Latency review: check request/state/scope signals before gate catalog, named-ID
  or content lookups. Focused results turns retain the existing RAG path without
  the additional whole-library content scan. Bypass regressions: **82 passed**.
- Review fixes: routing handoffs close before real tool execution. Late handoff
  calls continue in the same loop with existing receipts, trust state and budgets,
  preventing a restarted goal from replaying completed actions.
- Normalize title/filename and user-input tokens to NFC before splitting, keeping
  case for short acronyms; composed/decomposed Vietnamese forms gate identically.
- Review regressions cover a real reminder in a temporary DB followed by either
  late handoff, streaming/whole-turn clients, retained receipts/budgets and NFC/NFD
  combinations.
- Added a pure conservative library gate and `AYA_ROUTER_BYPASS` (default false).
  Eligible turns go directly to the turn model's tool loop, skipping rewrite,
  intent routing and quick planning triage; deterministic social shortcuts stay.
- Control-only `ask_library` / `plan_task` calls reset narration and hand off the
  original request to the existing routing/RAG or planning/task path. They never
  execute tools, consume call budgets, or enter task-step capability lists.
- Run metadata and opt-in traces record bypass, library signal, handoff and
  first-delta timing. Gateway failure before public output falls back to routing;
  missing catalog evidence also keeps the established path. Models unchanged.
- Required full backend command after latency review: **2230 passed, 3 skipped, 4 failed + 2 errors**;
  all six failures/errors are existing eval-runner socket binds denied by this sandbox.
  Focused bypass regressions: **82 passed, 0 failed**.
  Graphify AST refresh and whitespace checks passed.
- Commit blocked: `git add` cannot create
  `.git/worktrees/p1-10-router-bypass/index.lock` under this sandbox; changes remain unstaged.
- Head agent: keep the flag off until isolated G1/G2/G3 and warm first-text
  latency acceptance pass; independent probe/sealed questions remain untouched.

## 2026-10-27 — P1.9 agent answer and report streaming

- Review fixes: pending calls also emit desktop-supported started cards with
  placeholder arguments; full arguments update the same card. Attached chats
  reset partial reports when a durable failure answer replaces them.
- Shared OpenAI text streaming retries empty/whitespace attempts within the
  existing bound before visible output; task steps remain private and are not repeated.
- Agent turns stream answer text and pending tool-call cards from the gateway;
  narration remains visible and is included in the full persisted answer. Whole-turn
  callers keep their existing API, argument repair and schema validation.
- Task step control answers stay private; final reports stream to attached chats.
  Watchers reconcile queued deltas before durable answers and recover missing
  prefixes/tails for late subscribers or queue overflow without duplicate text.
- Retries stop after the first public tool/text delta; whitespace-only turns stay
  invisible. The configured turn model and desktop UI are unchanged.
- Validation after review fixes: required backend suite **2064 passed, 3 skipped, 0 failed**;
  Graphify AST refresh and whitespace checks passed.
- Review-fix commit blocked: sandbox denied creation of
  `.git/worktrees/p1-9-streaming/index.lock`; the seven changed files remain unstaged.
- Head agent: warm-backend “Mấy giờ rồi cậu?” first-text check remains pending
  (P1.9 acceptance target ≤ 4.5 s).

## 2026-10-27 — P1.4 faster agent turns and tool limits

- Agent turns use the configured router for bounded quick triage (8 s; failure
  keeps the single-turn path); only complex goals call the turn's Sol model for planning.
- Tool calls safely trim trailing JSON junk, validate the tool schema before
  approval/execution, and report invalid arguments as counted calls; repaired cards
  carry `repaired: true`. Web/search and code tools share process-wide sliding limits.
- Starting/resuming tasks wakes the worker across API threads. Execution history
  stays in SQLite and is filtered from streams and task inspection; step retry
  prompts include only that step's last 20 tool events.
- Completion saves the conversation report and in-app notification, then marks
  delivery before external dispatch. Durable notification/channel claims prevent
  duplicate notices after restart; a crash during dispatch can lose an external
  notice (at-most-once), while the in-app receipt remains.
- Validation: required backend suite **2006 passed, 3 skipped, 0 failed**;
  worker/task API checks **153 passed**; Graphify AST refresh and whitespace checks passed.
- Commit blocked: sandbox denied `.git/worktrees/p1-4-speed/index.lock` creation;
  implementation, tests and handoff notes remain unstaged in this worktree.
- Head agent: live first-text latency measurement remains pending (target ≤ 5 s).

## 2026-10-27 — P1.8b evaluation review fixes

- Scope planning/execution to each task's tool allowlist, persist it for restart,
  and fail scoring on out-of-list calls. Discard reset answer drafts; recover
  durable tool outputs/sources and distinct completed steps after restart.
- Reminder windows now start at goal submission; JSON criteria compare types
  strictly while CSV keeps numeric formatting coercion. Synthetic regressions
  cover all five findings; focused runner/task/worker checks: 146 passed,
  6 socket tests excluded because this sandbox denies loopback binds.
- The required full-suite command was attempted but its interpreter lacks
  FastAPI/other dependencies; a second run uses the existing repo virtualenv's
  site-packages: 2050 passed, 3 skipped, 4 failed + 2 errors, all six from denied
  loopback binds. Graphify AST update passed. Sealed suite untouched.
- Commit blocked: the requested `git add` cannot create the worktree's
  `index.lock` under this sandbox; changes remain unstaged.

## 2026-10-25 — P1.6b interaction primitives on the task runner

- Ported P1.6 onto P1.2/P1.3: tools `ask_user`, `remember`, `recall`, `forget`, `notify`,
  `read_artifact` + artifact store (results over 6,000 chars keep the multi-source
  formatting; the store holds the full text).
- A reply to a task waiting on `ask_user`/`need_user` is triaged (router model; triage
  failure → free-text asks resume, asks with options resume only on a match), recorded as
  `answer {text, ask_seq}` (atomic with `waiting_user → running`) and the worker continues
  the SAME step: the retry sees the question + answer and earlier `tool_result` events
  (with artifact handles); completed tools are not re-run. The chat stream attaches to it.
- `notify` reports macOS only when osascript exits 0 (`macos.notify` returns bool).
- Not run in this session: the full backend suite (the sandbox denied the pytest command).

## 2026-10-25 — P1.2 step budget review fix

- Check remaining step allowance before starting work; at the limit, pending
  steps stay pending and the task reports the budget stop as `waiting_user`.
- Preserve received step results and completion notes before a budget exit;
  TaskStore's strictly-exceeded usage semantics remain unchanged.
- Offline regressions verify actual file side effects, persisted step states,
  exact-limit completion and received results when elapsed time crosses a limit.
- Validation: required backend command **1798 passed, 3 skipped, 0 failed**;
  Graphify AST update and whitespace checks passed.
- Commit blocked: sandbox denies creation of the worktree Git `index.lock`;
  changes remain unstaged for the head agent to commit.

## 2026-10-25 — P1.2 report budget review fix

- Final-report elapsed time is charged before completion; crossing the budget
  emits a budget event and leaves the task `waiting_user`.
- Fake-clock regressions cover reports below/at/above the limit and reporting
  after an earlier budget stop, without duplicate budget events.
- Validation: required backend command **1792 passed, 3 skipped, 0 failed**;
  Graphify AST update and whitespace checks passed.
- Commit blocked: sandbox denies creation of the worktree Git `index.lock`;
  reviewed changes remain unstaged for the head agent to commit.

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

- Added persistent tasks/events, guarded state transitions, plans/steps, budgets,
  usage and atomic leases, plus `/tasks` inspection/create/cancel/pause/resume.
- Additive migration links `tool_calls.task_id`; deleting a conversation unlinks
  its tasks while preserving tasks and events. SSE contract is documented only.
- P1.2 foreground runner is implemented (entry above); background execution
  and UI remain in P1.3/P1.7.
- Validation: required backend suite **1753 passed, 3 skipped, 0 failed**;
  Graphify AST update and whitespace checks passed.
## 2026-10-25 — P1.5 capability awareness

- Tools declare capability groups; cached Vietnamese/English summaries feed
  chat and agent system prompts. Chat includes the always-present library;
  the agent sheet follows the enabled tools. RAG prompts remain unchanged.
- Router policy distinguishes casual action requests from questions about
  Aya's abilities; tool allowlists still gate the agent route.
- Review follow-up: the greeting shortcut accepts only complete social
  greetings; greeting-prefixed requests reach the router and keep allowlist gates.
- Further review: all personal-question and banter shortcuts now require a
  complete social message. Mixed vi/en social/action requests reach the router;
  fake-LLM regressions cover enabled tools and the disallowed-tool downgrade.
- Removed the conflicting blanket chat instruction against mentioning tools
  for capability/action questions. Head-agent live isolated-stack check pending.
- Required backend suite after further review: **1725 passed, 3 skipped, 0 failed**; Graphify AST
  update and diff whitespace check passed.

## 2026-10-25 — Local voice backend (Plan A)

- Optional `services/tts` CPU sidecar: VieNeu presets/approved Vietnamese clones,
  lazy VOICEVOX Japanese styles, central character credits and clone policy.
- Backend `/speech/*`, offline sidecar supervision, speech cleanup, cached
  Japanese translation through the configured router; chat/vision models unchanged.
- Follow-up audit: relative TTS paths survive the child's cwd change while
  preserving the venv interpreter symlink; fence cleanup handles incomplete
  openings, nested fences and inline-code prose. Offline flags are import-tested.
- Further audit (2026-10-25): silence fences inside lists/quotes, match inline
  backtick runs exactly, preserve nested Markdown link labels and remove URL
  targets with balanced/escaped parentheses. Code-only Japanese requests return
  204 before translation or synthesis; offline regressions added.
- Validation after further audit: backend **1626 passed, 3 skipped** (host denies nested Seatbelt);
  sidecar **41 passed**, zero failures. Required combined command exited 0.
- Setup and API contract: `services/tts/README.md`. Online model setup and real
  audio listening checks remain for the head agent; desktop integration is Plan B.

# RAG v1 RC1 accepted — 2026-10-22 (Claude, after Codex review)

- Release record: `12-RELEASE-RAG-V1.md`. Release SHA `3219b2bc`, rollback
  baseline `7fcc5bd9`; rollback drill on a copy of `data/` passed (backup,
  release, code-only rollback, restore + rollback).
- Final regression (`e7fec5ce`): acceptance 60/60 structural and **58/60
  content-correct** (2 partial, 0 fabricated); vague-ref 46/47.
- Codex's corrections recorded: sealed audits are samples (28–29 turns/set);
  acceptance 60/60 alone is structural, now also content-judged.
- Drill found that importing `app.main` ran the title refresh on the production
  DB (stamped a metadata marker, changed no title) — fixed in `3219b2bc`.
- Remaining issues moved to the maintenance backlog. **Released to production
  2026-10-22 20:28** (user approved): backup `data/backups/pre-rc1-20261022-202756`,
  health ok, 21/21 documents, 0 titles changed, smoke conversation correct.

# RAG RC — 2026-10-22 (Claude): gate met on two independent sealed sets

| Sealed set (one run each, questions by an independent agent) | Correct | Correct+partial | Fabricated | False abstention | Unanswerable declined |
|---|---|---|---|---|---|
| v3 (2026-10-19 code) | 71/87 = 81.6% (CI 72–88) | 88.5% | 1 | 13.8% | — |
| v4 (`1cb91b08`) | 81/95 = 85.3% (CI 77–91) | 94.7% | 0 | 4.2% | 11/12 |
| v5 (`fd814dbd`) | 90/104 = 86.5% (CI 79–92) | 94.2% | 0 | 3.8% | 12/13 |

- v4+v5 pooled: 171/199 = 85.9%. Gate (≥85%, 0 fabricated, ≤10% false
  abstention) met on both. Independent audits (28–29 turns each, raw pages):
  no false "correct", no missed fabrication; the judge is strict (2–5
  partials per set only miss points the question did not ask).
- Regression on `d1bb7747`: acceptance 60/60, vague-ref variants 45/47 (96%),
  0 fabricated, 0 false abstentions.
- After v5 (`8e65ba16`, `c6fc3884`): "the other one" with 2+ other documents always
  asks; another version of a listed document counts as unlisted; titles drop
  HTML. v5-11, v5-42, v5-29 t3, v5-23 correct on trace. 1510 tests.
- Open (v5, dev now): within-document retrieval misses (v5-08 visitor counts,
  v5-15 slide 16, v5-17 scanned appendix, v5-33 second rule), shared-number
  names ("Nghị định 85" = 85/2017 and 85/2024; two READMEs) answered for one
  only. Next phase per product goal: OpenClaw-style tools on the same
  router → evidence → answer → verify pipeline.

## 2026-10-22 (Claude) — v4 failures fixed; regressions green

- `c6458b1f`: unresolved document names ("bài MAE") and shared-name sets
  ("USDA" → two WASDE reports while the user means a 1905 bulletin) go through
  the router; "which of my files / reports / văn bản…" is library-wide; unit
  conversions stay chat. Traced live: v4-28, v4-30, v4-42, v4-21 correct; v3-76
  control unchanged. 1501 tests.
- Regression on `c6458b1f`: acceptance 60/60; **vague-ref variants 44/47
  (94%), 0 fabricated, 0 false abstentions** (was 41/47). Open: var-07 t2
  ("bài giảng kia" → wrong lecture), neg-02 t4 (3-way ambiguity should ask).
- `d1bb7747`: a vague reference that could mean several discussed documents
  makes Aya ask which one (router `ambiguous_referents`); a turn that switches
  documents tells the answer model which one it is about (var-07, neg-02 fixed
  on trace).
- `ae92f69f`: catalog titles reject TCVN3/VNI metadata, blank-date and gazette
  headers, chapter/section names; "THÔNG TƯ" titles take their subject line;
  existing libraries are re-titled once at startup (`title_refresh`, no re-parse).
- `0f267f61`: a restart no longer gives an interrupted ingest an empty active
  placeholder revision. 1507 tests.
- UI smoke test (Playwright, :5173 → :7790): answer streams with [S#] chips
  and figure cards, history and trace panel work.
- Sealed v5 being built by an independent agent for the final number.

## 2026-10-21 (Claude) — sealed v4: gate met out of sample

- **Sealed v4, one run on `1cb91b08` (20 new files, 8 Vietnamese, 3 scanned;
  95 turns written by an independent agent): 81/95 = 85.3% correct (CI 77–91),
  94.7% correct+partial, 0 fabricated, 4 false abstentions (4.2%), 11/12
  unanswerable turns abstained.** Gate (≥85%, 0, ≤10%) met on the point
  estimate; the crashed turn (empty gateway completion) counts as incorrect.
- Independent audit (28 turns, raw pages): no false "correct", every sampled
  number found in the documents; the judge is strict — 5 of 13 non-correct
  turns lose only must_mention points the question did not ask (audited
  estimate ≈ 90%). Official number stays 85.3%.
- Remaining failures: v4-24 (TT 75 annex count) and v4-28 (MAE Figure 7)
  false abstentions; v4-30 router said the library holds only WASDE (Bulletin 59
  missed); v4-42 t3 off-topic conversion refused (library-topic rule too
  eager); v4-21 library inventory missed two files; v4-16/45 omitted items.
- `0c5acfbb` chat() retries empty completions (v4-13 crash). v4 is a dev set now.
- Codex quota: vutlpro Plus limit hit 2026-10-21 (reset 21:29); uclab Team
  workspace is out of credits (owner must refill).

## 2026-10-21 (Claude) — sealed v3: first out-of-sample number

- **Sealed v3, one run (19 docs: native/scanned PDF, slides, DOCX, MD, TXT; 87
  turns, en/vi): 71/87 = 81.6% correct (CI 72–88), 88.5% correct+partial,
  1 fabricated number, 12 false abstentions (13.8%).** Gate (85% / 0 / ≤10%)
  not met. Judge Sonnet; head spot-check by an independent agent on 28 turns
  (32%) against the raw documents agreed 27–28/28. Scanned PDFs 9/9, DOCX
  10/15. Files: `data/retrieval_eval/sealed/v3/judged-aya-20261019.jsonl`.
- Failure causes (ledger rows 15–20): loose catalog name matches decided the
  scope without the router (a title "THÔNG TƯ" captured every "thông tư N";
  "the English article" stopped at the Vietnamese one); empty tables on scanned
  pages; "cho tôi xem" read as an image request; an unlisted decree answered
  from memory; ingest hung on a vision call and retries hit leftover rows.
- Fixed generically: `0de489a6`, `78810da1`, `072984ec`. v3 is a dev set
  from now on.
- **v3 dev rerun (same 87 turns, after the fixes): 79/87 = 90.8% (CI 83–95),
  95.4% correct+partial, 4 false abstentions, 1 fabricated** (v3-24: an
  unlisted paper answered from memory). 13 turns up, 5 down (v3-02 t4 is model
  variance, correct on trace; v3-38/73 generation/retrieval variance; v3-24 and
  v3-76 t3 routing) → `b16fabeb`: unlisted-document and library-topic questions
  search the library; both correct on trace, chat control unchanged. 1498 tests.
- Regression (`b16fabeb`): acceptance 60/60 turns; vague-ref variants 41/47
  (was 42; 0 fabricated). Their persistent failures (var-01 t2/t3 "bài kia",
  var-04 t3 "the first paper") were deterministic shortcuts keeping the active
  document → `d53e122a`: a vague reference in a document conversation always
  reaches the router; all 11 traced turns of var-01/04/09 correct.
- Sealed v4 built by an independent agent (20 files, 95 turns, colliding
  generic titles); run once on `d53e122a` (`sealed/v4/run_sealed_v4.sh`, :7794).

## 2026-10-19 (Claude) — RAG rounds on GPT-6 (dev estimates; v2 is no longer sealed)

- Aya answers on cx/gpt-6.1-sol, router cx/gpt-6-luna (user's choice); UI and
  eval runners no longer force gpt-5.6-sol.
- Six measured rounds (ledger `11-FAILURE-LEDGER.md`): vague-reference
  variants on a held-out library 34 → 40 → 42/47 (89%); sealed-v2 merged dev
  estimate 50% (sealed) → 81.5% → **83.7% (CI 75–90), 0 fabricated, 5.4% false
  abstention**; acceptance 20/20 throughout.
- Generic fixes: model router resolves vague references; named 2–3 document
  sets and one-sided comparisons cover every document; router picks beat weak
  rewrite entities; layout-preserving + Apple Vision OCR for scans; per-claim
  [S#] citations with UI chips and a cited-number check; question-focused
  sections led by per-document hybrid search for each router sub-question;
  whole-document re-answers on typographic apostrophes and with companion
  documents; crash fixes (Decimal overflow, StopIteration).
- Offline end-to-end stream tests (`tests/test_agent_stream_e2e.py`); 1489 tests.
- Next: sealed v3 (independent corpus and questions, one run) for an
  out-of-sample number.

## 2026-10-18 (Claude) — v2 after fixes (dev estimate) and agent harness

- Rerun of the 40 failing conversations + 10 controls on the fixed code,
  judged by gpt-6-astra through the new harness (`judged-rerun1-20261017.jsonl`),
  merged with the 31 untouched turns: **60/92 = 65.2% (CI 55–74%)**,
  82.6% correct+partial (sealed baseline 50.0% / 70.7%); 13 false abstentions.
  23 turns moved up to correct. Controls 8 C / 2 P (astra is stricter than the
  Claude judges on minor omissions; head spot-check: no real regression).
- **2 numeric errors (gate is 0):** v2-07 attributes the World Bank's 8.3% H1
  growth to ADB (8.2%) and the post-verifier did not catch it; v2-63 t3 reads a
  scanned SEP table whose OCR flattened rows and columns ("3.8 | 3.4 | 3.1 |
  3.6 …"), so year/edition cannot be recovered. Next: structured table OCR for
  scans; verifier must check attribution across documents.
- Agent harness (`tools/harness`, plan 10): Codex accounts vutlpro + uclab
  (browser login; Team workspace blocks device auth), shared skills in
  `.agents/skills`, context7/playwright MCP.

## 2026-10-16 (Claude) — sealed v2 (independent corpus, 18 docs, 92 turns)

- Run once with cx/gpt-5.6-sol on code `5d882208`, judged by two
  independent Claude sub-agents (`sealed/v2/judged-aya-sol-20261016.jsonl`):
  **46/92 correct = 50.0% (CI 40–60%)**, 70.7% correct+partial, **0
  fabricated numbers**, 28 false abstentions (30%). Unanswerable S10 7/8.
  Weakest: cross-document C1 3/17, C2 6/16, multi-turn S7 5/14, scanned
  PDFs 0/7, multi-document 7/26. en 22/47, vi 24/45.
- Generic causes found and fixed (`91d37dd4` … `7ed0bd98`): guessed focus
  bypassed its retrieval check (compared with this turn's own state); title
  heads ("ReToolSQL:") and lower-case file acronyms ("fomc") were not names;
  generic filename phrases pinned the wrong edition (period conflict now
  defers to the router; editions resolved by named period; 2–3 matching
  documents read together instead of a canned clarification); long reports
  (>160k chars) never reached whole-document context (now question-focused
  sections); visual words ("slide", "national figure") triggered a canned
  refusal; language detection (" bro" in "broken", accented place names);
  "bài kia" / "the other paper". The set is regression-only from now on.

## 2026-10-15 (Claude) — sealed multi-format evaluation (plan 09)

- Corpus (sub-agent A): 19 public documents, `data/retrieval_eval/sealed/v1/`
  (8 native PDF incl. 2 Vietnamese releases, 2 scanned PDF, 4 DOCX, 3 MD/TXT,
  2 slide decks; 12 en / 7 vi). Questions (sub-agent B, independent, unseen
  by the head before the run): 89 turns / 75 conversations, groups S1–S10.
- Ingest through Aya's own pipeline exposed generic bugs, fixed before the
  run (`b1c3df6b`): surrogate characters dropped a PDF; Vietnamese
  administrative headers became titles; DOCX/setext/year-ending titles.
- **Sealed result** (Aya, cx/gpt-5.6-sol, judged by sub-agent D, head
  spot-checked 13/89 and agreed): **75.3% correct (CI 65–83%), 85.4%
  correct+partial**, 1 fabricated number on 12 unanswerable turns, 12 false
  abstentions. By language: vi 80.0%, en 70.5%. Weakest: cross-document S5
  44%, figures S3 60%. Gates (85% / 0 fabricated / ≤10% false abstention)
  NOT met. This is the honest out-of-sample number; the set is
  regression-only from now on.
- **Plan A (2026-10-16):** router query_translation as a retrieval variant
  (s21 Vietnamese→English scan fixed), short-title aliases (s62 fixed),
  compared documents read whole from the first answer (`ea933885`), OCR
  budget 64 pages (`a7b4eaac`, found while ingesting v2: a 33-page scan had
  every third page read). Rerun4 of open v1 cases: 6 C / 2 P / 3 I, 0
  fabricated. Known open: untitled scans lose description matches (s22,
  CPI scan vs labour release); comparability wording (s34).
- **9router:** both cx accounts work again (re-login 2026-10-16 15:03).
- **Comparisons fixed (2026-10-16, `59755a66`, `9cf11db8`, `7b6c053f`):**
  v1 S5 cases s33/s34/s40/s41 all correct on rerun7 (were 1 P / 3 I).
  Generic causes: the post-verifier ranked only the first 12 sources, so
  whole documents (appended last) never reached it and correct lines were
  deleted; years drove the whole-document windows; "RAG" title acronym was
  blocked as an app word; English questions had no explicit answer language.
- **After fixes (dev estimate, set no longer sealed):** rerun3 of the 29
  failing/control conversations judged 25 C / 8 P / 6 I, 0 fabricated;
  merged with the 50 untouched (originally correct) turns: **84.3% correct
  (CI 75–90%), 93.3% correct+partial, 0 fabricated, 6.7% false
  abstention** (sealed baseline 75.3% / 85.4% / 1 / 13.5%). Remaining:
  cross-document comparisons S5 4/9 (s33, s34, s40, s41), Vietnamese
  question → English scanned doc (s21), CPI scan vs labour release (s22),
  sticky focus on a new document (s62). Acceptance c03–c08 20/20.
- **Embedding bake-off** (sub-agent C, `sealed/v1/embed_bakeoff/report.md`,
  retrieval-only, hybrid top-10, 60 sealed turns): embeddinggemma:300m
  hit@1 0.850 / hit@5 0.950 (vi 0.806, en 0.897), index 145 s, query 42 ms;
  qwen3-embedding:0.6b 0.850 / 0.950; bge-m3 0.800 / 0.933; qwen3-embedding:4b
  0.850 / 0.983 at 21× index time and 9× query latency. **Keep embeddinggemma.**
  Pure vector beats hybrid on doc hit@1 (0.917 vs 0.850); measured and
  rejected: FTS IDF term pruning (vi hit@1 0.806 → 0.774) and lower FTS RRF
  weight (no gain). The gap likely comes from card routing / channel mix,
  not the embedding model. Open: vi question → en scanned doc (s21) misses
  for every model (cross-lingual).
- Reruns of the 29 failing/control conversations: rerun1 21 C / 7 P / 11 I
  (figures, s09, s62 fixed; controls kept); a "switch to top-ranked doc"
  rule hurt s22/s51 (dense Q2 report dominates rankings) and a guessed-focus
  check dropped focus on vague follow-ups (acceptance G4 12 → 8) — both
  fixed (`00dd9d65`, `11fc722d`); c03–c08 back to 20/20.
- Causes and generic fixes (`f20d37cf`): model-signalled missing context
  (marker) for whole-document re-answer, dominant-document candidate, title
  acronyms (RAG), evidence-backed check of guessed focus, caption-based
  figure answers without pixels, comparability check before cross-document
  arithmetic, full-document cap 160k.

## 2026-10-14 (Claude) — misspelled names, focus, titles, formulas, post-verify

- **Focus on artifact follow-ups fixed.** Dataset/metric names (IEMOCAP,
  LSSED, MPCL) were treated as "new paper" and dropped sticky focus, so
  "Show Table 3…" after an ASPIRE turn returned LPMN's Table 3. An entity now
  switches papers only if it resolves to exactly one other document; ambiguous
  entities no longer pick an arbitrary document.
- **Real titles.** Catalog titles were author lines / body sentences for every
  PDF. New `app/catalog/titles.py` (largest bold page-1 line, rotated arXiv
  stamps skipped, missing spaces restored; Markdown H1; filename fallback).
  `scripts/backfill_document_titles.py --db-path … [--apply]` ran on the eval
  clone and on production `data/sqlite/app.db` (backup:
  `data/sqlite/backups/app-before-title-backfill-20261014.db`).
- **Misspelled / described names.** Catalog fallback: edit-distance name match
  (only for words absent from library text, so "whisper" stays a word) and
  rare-title-word description match. Router prompt lists the library
  ("L<n>: title (file)") and may return `library_document`, used as focus and
  as a local anchor (fixes Vietnamese descriptions of English titles).
- **Wrong table numbers** yield to a clearly described table; the direct table
  answer says "You mentioned Table 1, but … is Table 2". Cache v35.
- **Formulas:** KaTeX rendering (`$$`, `\[ \]`, `$`, `\( \)`; money kept as
  text), prompt rule to write LaTeX only from excerpt text.
- **Step B:** `ANSWER_VERIFY_MODE=post` (default) streams first, flags lines
  with the legacy validator + sourcing check, and one model call keeps /
  rewrites / removes only flagged lines (`message.reset`). `gate` = legacy.
- **Post-verify measured.** Flagging on `numeric_probes_v3`: 47/60 wrong
  answers flagged, 26/60 correct answers pay one extra call. Sol's verdict on
  the 12 hardest misses (period / negation / ambiguous / borrowed numbers) +
  their controls: 23/24 correct (only v3-05-amb-wrong kept). On live
  acceptance turns the legacy validator flagged 6 correct answers; Sol kept
  all 6 unchanged, 0 errors, 0 bad rewrites.
- **Formula retrieval.** `searchable_text` maps Unicode math letters to plain
  letters for FTS + embeddings (`scripts/refresh_search_text.py` applied to
  clone and production; backups `app-before-search-refresh-20261014.db`,
  `lancedb-before-search-refresh-20261014`). Formula questions add the
  `training_method` facet; reserved passages rank by IDF-weighted overlap.
  Per-document cap kept on purpose (removing it drops public-36 to 0.514).
  Cache v36.
- **Round 3 acceptance** (`aya-acceptance-round3-20261014.json`): G1 20/20,
  G2 18/18, G3 10/10, G4 11/12 (c11t3 was a checker false positive: honest
  caveat after a correct answer), G5 15/15. First token median 3.4 s, p95
  12.7 s (slow turns = vague follow-ups: router + LLM rewrite were serial).
  Manual review found one real miss the checker passed: c03t4 (KST table on
  IEMOCAP/LSSED) lost focus — dataset names read as a topic switch.
- **Fixes after round 3** (`37e044e6`, `6e7f9734`):
  - post-verify checks every numeric line (`ANSWER_VERIFY_SCOPE=numeric`,
    default; `flagged` = old). v3 probes: wrong caught 47 → 58/60, no correct
    number changed;
  - verifier sees full sources (was cut at 2.4k chars → deleted correct late
    table rows); mass-removal verdicts ignored;
  - rewrite runs concurrently with the router;
  - router naming the active paper, or a table/figure/formula ask without
    another paper name, keeps sticky focus;
  - checker: table attach needs printed values; refusal detected at opening.
- **2026-10-15:** complex-50 rest: hard_negative_abstention 10/10,
  implicit_comparison 2/2, rag_004 pass; id-referenced figure/table asks
  ('Bảng 2 trong file <uuid>') 0/10 and 1/10 → library document ids in a
  message are explicit references and force retrieval (`5a472996`,
  `2d47dbe3`): figures 10/10, tables 7/10 (rest ask for 'Bảng 0', a
  zero-based label in Codex's generator; Aya says no Table 0 exists).
  MTRAG rerun with the stricter grounding rule (`a6734bb2`): abstention
  0.733 → 0.80, token F1 0.238 → 0.261, recall 0.486 → 0.514.
- **Codex single-turn suites (adapted, `evals/codex_adapted/`):** casual-50
  49/50 → wb_011 fixed ('việc' fuzzy-matched ViSEC; diacritic words are no
  longer typos, `216fac4e`); ragbench-25 all pass except rag_004 (two papers
  described by content; router only sees titles) → described multi-paper
  questions now scan the library (`38929c21`); complex-50 first 18/18 (rest
  re-running). SPIQA/MMLongBench three-mode (3+3): Aya 6/6.
- **Public suites (Codex downloads), 2026-10-14:**
  - WildBench routing (50 real-user chats): 48/50 stay chat. One false
    activation came from my named-term retrieval override (pasted table's
    capitalised words) → fixed `0617a115`; one router pick of a library paper
    for an essay prompt (open).
  - MTRAG e2e (same 15 stratified cases as Codex's v1): token F1 0.198 →
    0.238, recall 0.437 → 0.486, abstention 0.733 (unchanged). Unanswerable
    turns are sometimes answered from general knowledge (e.g. "Mario Mars" →
    Bruno Mars). Aya's rewrite hit@5 0.375 vs original 0.5 on 8 scored cases.
- **Router scope/presentation** (`e48cec53`): intent regexes are now
  fallbacks; evidence of absence (term counts) for library questions,
  ambiguity rule (`369dcb1f`). Targeted hard rerun (6 conversations): 19/28,
  H8 0/7 → 2/7, H9 4/5.
- **Hard suite r2/r4 and quota (2026-10-14 late):** always-on full-document
  context lifted the judge to 56/90 (r2) but exhausted both 9router accounts
  after 9 turns of r3 → `FULL_DOCUMENT_CONTEXT=auto` (default; re-answer
  with the whole paper only when the excerpt answer reports missing info),
  `always`, `off`. Later fixes: verbatim tables only on show requests
  (`3e0633e9`), questions about a table answered by the model, asked deltas
  computed (prompt no longer forbids it), header-aware table matching,
  several misspelled names per query, library scan with verbatim term pass.
  r4 partial (h01–h05, 32 turns): judge 21/32.
- **Codex suites end to end (post mode):** smoke-8 5/8, dev-20 12/20,
  regression-60 36/60 by Codex's checker, but almost every fail is the legacy
  validator flag (`answer_validation:unsupported_metric_values`), which is a
  gate-mode criterion. Numeric audit (`scripts/audit_numeric_faithfulness.py`,
  terra vs DB tables/passages/figure descriptions) + manual check found real
  issues: post-verify turned "Wav2Vec 2.0" into "Wav2Vec 0" (fixed
  `e97d9575`), Figure N of the focused paper not fetched (fixed `eeeb33b9`),
  one overgeneralisation (KST "3 CCAB best on both datasets").
- **Hard suite** `evals/aya_hard_v1.jsonl` (91 turns, independent author,
  traps on paper inconsistencies). First run, terra judge ≈ 43/89:
  H1 12/17, H2 4/7, H3 3/8, H4 9/14, H5 3/7, H6 4/8, H7 7/16, H8 0/7, H9 1/5.
  Causes: details missed by a 16k excerpt window; library-wide questions
  answered from one paper; short Vietnamese words fuzzy-matched to names.
  Fixes: whole focused paper in context (`FULL_DOCUMENT_CONTEXT`, `4aa7197c`),
  per-document library scan, fuzzy/router focus fixes (`d27eeb7a`).
- **Persona restored** (`eeeb33b9`): the prompt banned anime tone in
  technical replies, i.e. nearly every paper answer.
- **Round 7 (after `160fbab3`, current code):** structural G1 20/20, G2 18/18,
  G3 10/10, G4 12/12, G5 15/15 (G5 rerun separately after a quota stop).
  Terra judge: G1 19/20, G2 16/18, G3 10/10, G4 11/12. First token median
  2.7 s, p95 7.6 s. Remaining judge fails are sub-points: c01t2 "three
  parallel streams", c04t4 paper uses both "Contrastive Supervision/Guidance
  Leg", c09t5 sub-figure (a) not described for a loss question, c10t1 core
  idea without dataset names. Both 9router accounts hit quota once
  mid-run (judge now retries per turn).
- **Biggest find (`160fbab3`):** `graph._format_retrieved_docs` capped the
  answer prompt's excerpts at 5,200 chars and silently skipped later
  sources, so the 10-source / 16k context from plan step 1 never reached the
  model (a formula passage ranked 4th was invisible; Aya said "the paper has
  no formula"). Cap is now 24k (composition already bounds the budget).
  Retrieval-level metrics (public-36, local-60) never saw this because they
  stop at composition — judge answers end to end.
- Round 5/6 (before that fix): structural 80/80; terra judge G1 19→18/20,
  G2 12→13/18, G3 8→9/10, G4 8/12. Post-verify now also sees the recent
  conversation (follow-ups answered from an earlier table lost values).
  c08t3 label corrected (A+V fully-supervised = 63.2/60.8 per Table 5).
- **Round 4 + terra content judge** (`scripts/judge_aya_acceptance.py`,
  `aya-acceptance-round4-20261014-judge.json`): structural checks G1 19/20,
  G2 18/18, G3 10/10, G4 12/12, G5 14/15, but content judge G1 18/20,
  G2 13/18, G3 8/10, G4 11/12. Structural checks overstate quality; use the
  judge from now on. Causes fixed in `e2cca92c`: overview anchors on specific
  questions, formula asks getting training anchors, lexical promotion
  counting expanded neighbourhoods + function words, table-number correction
  reading retrieval expansion terms, post-verify reading `content` instead of
  the expanded excerpt (deleted correct CMDM values). public-36 0.653 → 0.681.
- G5 fuzzy acceptance (15 turns): 6/15 → 14/15 → f15 fixed after cache bump.
- Backend 1,392 passed; desktop build pass. A first round-2 run was voided by a
  9router outage (76 ConnectError runs); evaluator now aborts on provider
  failures instead of scoring empty answers.

---
Older entries (before 2026-10-13): `docs/archive/handoff-history/00-STATUS-before-2026-10-13.md`.


### 2026-12-08 — S3b screening answers worktree
- Implemented context-scoped confirmations, conservative authorization/self-ID rules, bounded 9router survey answers, enriched languages/projects, and per-control/endpoint ownership preserving later edits. Panel has question overrides, verified apply-before-save, cancellation and document/run checks; no submissions.
- Validation: requested backend suites plus new answer tests **86 passed, 1 skipped** (real offline datasets unavailable); typecheck/build and 3 ownership tests pass. Full extension suite **3 passed, 30 failed at setup**: localhost fixture listener denied with EPERM. Escalation requests for browser tests and dependency downloads were rejected. Browser acceptance and real-data geography integration remain unverified. Graphify rebuilt from the initially missing graph; no production data writes or commits.

- 2026-12-08 — S3b review fixes: affirmative country-bound authorization, Formily/UD widgets, URL-derived job/city context, self-ID fact invalidation, agreement surveys, corrected proficiency candidates and fallback application identity. Backend 107 passed/1 skipped; typecheck/build and 7 in-process extension tests pass. Browser tests remain blocked by localhost EPERM (33 startup failures); unsandboxed approval rejected. No submission/commit or production data writes.

