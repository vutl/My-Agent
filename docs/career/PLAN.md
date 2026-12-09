# Career Agent and harness upgrade — revised plan (Phase 0, 2026-12-07)

This plan replaces the draft from an outside design review. It was checked against the code of Aya
(local `main`, which is ahead of `origin`), Agent-Harness (`5e49672`) and the archived job crawler.
Requirements and their status: [REQUIREMENTS.md](REQUIREMENTS.md).

## 1. What the code actually has

### Aya
- Deep research already has model-written synthesis with per-claim verification
  (`research_synthesis.py`, v9). `research_writer.py` is only the fallback. The outside review read
  `origin/main` from 2026-11-14 and missed this.
- Aya already uses `agent_harness.core` v0.4.0: `EventStore` timers and a `Worker` run scheduled
  research and the hourly file backup (`services/research_schedule.py`).
- Reusable for the career work:
  - the OpenAI-compatible client to 9router;
  - Typst (system fonts include Times New Roman);
  - the tool registry with approval flags;
  - task worker, notifications (desktop, Telegram) and reminders;
  - Litestream plus the R2 file backup.
- **The local API has no authentication.** `:7777` relies on CORS only (origins: the desktop app and
  Vite). A browser extension bridge must not extend that: it needs its own token (§3, D4).
- Large modules exist (`rag_service.py` 261 KB, `evidence_validator.py` 243 KB). Splitting them is
  worthwhile, but it is unrelated to this plan and has its own regression risk. Not scheduled here.

### Agent-Harness: the outside review's claims, checked
| Claim | Verdict | Evidence |
|---|---|---|
| Verdicts are not schema-validated | true | `pipeline.py:31` parses JSON only; `{}` from plan review counts as approval (`:175`) |
| Failed or empty reviewer call can pass | partly | non-JSON → revise; schema-invalid JSON or `result.ok=False` with JSON passes |
| Executor failure, missing tests, no-change rounds unhandled | true (pipeline) | `result.ok` unchecked (`:215`); no test command = pass (`:78`); `serve.py` handles no-change |
| Budget checked only after calls | partly | ledger checked before each call, but no estimate of the next call; `max_tokens` checked after a turn |
| Lease recovery can repeat side effects | true | lease 1800 s, fixer timeout 5400 s, no heartbeat; `finish` ignores owner; push-then-PR not idempotent |
| Worktree presented as a sandbox | partly | docs say "isolated"; DESIGN mentions a Seatbelt/bwrap sandbox that does not exist |
| Thin tests for cancellation, crash, concurrency, approval races | true | no multi-claimer test; no lease-expiry-mid-handler test |
| Sequential tool calls; no subagent tool; no task graph | true | `core/agent.py:94`; DESIGN lists a `task` tool that is not implemented; fixed pipeline |
| Core is synchronous | true | no `async` in `src` |

### Archived job crawler
- **Reusable:**
  - the `JobRecord` field list;
  - the whitespace, closed-job and junior-role helpers;
  - the schema.org `JobPosting` parsing, to turn into a generic "URL → job" extractor;
  - the MV3 messaging skeleton of the capture extension.
- **Drop:**
  - Indeed and TopCV HTML scrapers;
  - the Playwright crawler that hides automation and pays a CAPTCHA-solving service;
  - session scripts and one-off tools.
- **The archive contains secrets.** Do not copy them; the user should revoke or delete them:
  - a hard-coded CAPTCHA-service API key;
  - a full browser cookie export with live sessions;
  - a whole Chrome profile with saved logins;
  - saved site sessions.
- It has no ATS (Greenhouse, Lever, Ashby, Workday) code. Those connectors are new work, on public
  job-board APIs.

## 2. Decisions

| # | Decision | Why |
|---|---|---|
| D1 | Career domain code lives in Aya: `backend/app/career/`. The browser runtime starts as `backend/app/browser/` plus `apps/browser-extension/` in this repo, with no imports from `app.career`. It moves to its own package after 2–3 different use cases run on it. | Avoid splitting before the interface is proven; keep the boundary clean from the start. |
| D2 | Extension first (the user's own Chrome, sessions, rendered DOM). Playwright drives tests on fixture pages, not users' sites. | Works behind logins and site protections because the user opens the page; no anti-bot fight. |
| D3 | File upload: the content script fetches the CV bytes from the local backend and sets them on the `<input type=file>` with a `DataTransfer`. Native messaging only if a portal rejects that. | One component fewer to install. Verify on Greenhouse and Lever fixtures in S2. |
| D4 | Bridge security: <ul><li>a pairing token created by the backend, entered once in the extension, sent as `Authorization`;</li><li>career and browser endpoints require it;</li><li>the extension origin is pinned in CORS;</li><li>page content is untrusted data, never instructions.</li></ul> | The local API has no auth today. |
| D5 | The master CV is rendered from the profile with Typst in the user's resume layout; tailored CVs are plans over profile facts. No PDF editing. | Exact layout, verifiable content, versioned output. |
| D6 | Job sources: <ul><li>public ATS APIs: Greenhouse `boards-api.greenhouse.io/v1/boards/{b}/jobs/{id}?questions=true`, Lever `api.lever.co/v0/postings/{c}/{id}`, Ashby `api.ashbyhq.com/posting-api/job-board/{org}`;</li><li>JSON-LD `JobPosting`;</li><li>pages the user sends from the extension.</li></ul>No LinkedIn or Indeed scraping. | Terms of service; reliability. |
| D7 | CAPTCHA, login wall or unexpected domain: pause as `waiting_user`; never solve or retry automatically. | Safety and terms. |
| D8 | No automation of consumer AI web apps (ChatGPT, Claude, Gemini). Figure generation and cross-checks go through official APIs as a later skill. | Their terms forbid automated access. |
| D9 | Harness grows only where a slice needs it (§4). No general workflow engine, DAG or supervisor before S5/S6 show the need. | Avoid building the framework before the product. |

## 3. Slices

Each slice ends usable and measured. "Model calls" counts calls to 9router.

### S1 — Career profile and CV tailoring (done 2026-12-07)
- `career/profile.py`: Pydantic schema. Each fact has an id, a source and a status; suggested facts
  are never usable. The file is stored at `data/career/profile.json` (mode 600, backed up to R2).
- `career/render.py`: Typst CV in the user's layout. The plan decides what to show; organisations,
  roles and dates are always printed from the profile. Page limit with deterministic trimming; text
  extraction check.
- `career/tailor.py`: 3 model calls (analyse on the router model, plan and verify on the answer
  model). Code rejects:
  - bullets citing another job's facts;
  - numbers not in the cited facts;
  - skills not in the profile.

  A rewording the verifier does not accept reverts to the original sentence. All jobs are kept.
- Output: `~/Aya/career/applications/<company--title>/<time>/`, containing:
  - `resume.pdf` and `resume.typ`;
  - `job.json` and `job.txt`;
  - `plan.json`, `report.json` and `meta.json` (sha256 of profile and PDF, cited fact ids).
- API `/career/profile|master|tailor|documents`; chat tool `tailor_cv` (group `career`).
- Measured live on one Greenhouse posting: 2 pages, 10 rewordings verified, 0 rejected, 71 s, 3 calls.
- Open:
  - the user answers the profile questions (degree wording, internship employer, publication status,
    location, work authorization, the suggested Aya and Agent-Harness projects);
  - an LLM importer for new CVs, checked so every bullet must be found verbatim in the source CV;
  - a fixture set of 10 real postings across roles, judged for fabrication (target 0) and relevance.

### S2 — Browser companion MVP (done 2026-12-07)
- **Extension** (`apps/browser-extension/`, TypeScript, MV3, side panel):
  - **Perception, form mode.** Visible interactive elements with resolved labels (label/for,
    aria-labelledby, placeholder, nearby text, fieldset legend), type, required, options and
    constraints, section path. Elements are addressed by `ref` plus a `stateVersion`; handles stay in
    the page.
  - **Diffs.** A MutationObserver produces added, removed and error changes.
  - **Resolver L0 (deterministic).** `autocomplete` tokens, input types, label and name rules (EN, VI,
    KO), section context ("Education → Name" is not the applicant's name). Maps to profile keys.
  - **Actions.** fill, select, check and upload, each with a precondition (ref still valid, value
    empty or owned by Aya) and a postcondition (value read back, validation message captured). Fill
    one field, or the whole form. Never overwrite what the user typed.
  - **Unresolved fields** are highlighted; no model call on focus, click or hover.
- **Backend** (`app/browser/`):
  - pairing token (D4);
  - `GET /browser/profile-values` returns only the keys asked for;
  - `GET /browser/artifact/{id}` returns the CV bytes for upload;
  - an audit log of actions.
- **Tests:** static fixture pages modelled on Greenhouse, Lever and Ashby forms, plus a hostile page
  (prompt injection in labels, a hidden field, a cross-origin iframe). Run with Playwright and the
  unpacked extension.
- **Exit gate:**
  - on the fixtures, ≥ 98% precision on standard fields and 0 overwrites of user input;
  - the correct tailored CV uploaded;
  - 0 model calls.

- Result (2026-12-07): `apps/browser-extension/` (MV3, side panel, content script injected on demand)
  and `backend/app/browser/` + `/browser/*` (pairing token + Host check, profile values by key, CV bytes,
  audit). Fixtures: precision 45/45, recall 45/45, 0 overwrites, 0 model calls; e2e with the unpacked
  extension passes. The fixtures were written with the code, so the honest check is the live read-only
  scan of 4 public forms (Greenhouse, Lever, 2× Ashby): 24/24 matched fields correct after two fixes
  (phone-country picker, hidden hint text in labels).
- Open: react-select style comboboxes, forms in cross-origin iframes (Greenhouse embeds), an in-page
  suggestion chip on focus, date fields.

### S3a — Form engine: stateful interaction (next, decided 2026-12-07)
S2 fills flat fields. Real portals (Jobright on TikTok Careers shows it) need a stateful engine:
- **Hierarchical form model:** sections, repeatable entries (education, employment, projects), add
  and remove buttons, per-entry fields.
- **Reconciliation:** desired state (profile entries) vs actual state (page entries). Click Add until
  the counts match, fill each entry, keep entries that are already right. Remove only entries Aya
  created. Values the site prefilled from the CV are shown as a diff and fixed only after the user
  confirms. Values the user typed are never touched.
- **Component handlers:** text, textarea (job bullets), native select, react-select style combobox,
  autocomplete (school), date and month pickers, radio, checkbox, file, modal, multi-step navigation.
- **Execution:** per-field state (pending, filling, verified, failed, skipped, requires_user),
  progress per section, skip, cancel, bounded retries, mutation-driven rescans (debounced).
- **Pairing without typing:** Chrome Native Messaging host restricted to the extension id.
- **Site adapters:** TikTok Careers first (the user's live form), then Workday.
- **Measured** on captured structures of real forms (TikTok, Workday, Greenhouse, Lever, Ashby):
  completion and correctness per site, 0 user values overwritten, 0 model calls.
- Not in S3a: LLM discovery of unknown widgets, vision fallback (only if L0–L2 fail on real sites).
- Progress 2026-12-07: atsx adapter (TikTok Careers) with add/remove, ARIA combobox handler (search with
  shorter fallbacks: "Chung Ang University" → "Chung"), month-range picker handler (Present), plan →
  apply with confirmations, progress and cancel in the side panel, `/browser/profile-entries`.
  Fixture modelled on the captured TikTok markup: 4 engine tests + panel e2e pass. Live plan on the
  user's TikTok form (read-only): 7 adds, 1 replacement proposed (site-parsed school and dates), 4 extras
  reported, English already right. Open: TikTok project-section labels unverified, flat-field pass for
  atsx comboboxes (phone country code), Workday adapter, Native Messaging pairing, generic (non-atsx)
  repeatable-section detection.
- Fixes 2026-12-07 (first live run stalled): TikTok's education end picker has no Present. The engine
  now uses the profile's `expected_end` (Education field) or keeps the start, closes the picker and
  asks the user for the date; it never guesses one. A future end date counts as "present". Open
  dropdowns are closed after any failed handler and before add/remove (an open picker swallowed the
  next clicks). The resume input is found via class-titled blocks ("createFormSection-title": Resume)
  and container classes ("uploadResume"); uploaded file names are dropped from labels. The panel runs
  one action at a time (Save had been re-binding Apply on each click), and injects a fresh content script
  when the old one is orphaned by an extension reload. 16 extension tests pass.

### S3b — Job intake, answers, mapping cache (was S3)

- Follow-up (2026-12-09): completed `.ud__select__selector`, `.ud__select__dropdown` and
  `.ud__select__list__item` support, fixture controls/wording/options, and the exact proficiency lists
  (A2 includes Beginner). Cancel now belongs to the whole panel action instead of section progress;
  delayed-answer cancellation/navigation regressions run in-process. Requested backend gate 15 passed;
  answer suite 92 passed/1 skipped; extension typecheck/build and 11 in-process checks pass. Full
  `npm test` still has 34 fixture-startup EPERM failures; escalation rejected, browser gate unverified.

- Review fixes (2026-12-08): affirmative country-bound authorization assertions replace substring
  matching; general self-identification wording retains relevant-facts fingerprints; subjective job
  information agreement surveys can reach the model. Fallback application identity accepts a distinct
  job URL plus title/text without requiring a company. A1/A2 prioritize Elementary and proficiency
  alternatives are complete. Formily/UD discovery, labels, readonly inputs and persistent multi-select
  fixtures use the supplied class structure; resume URLs derive the credentialed job-detail endpoint
  and city context. Numeric posting IDs bypass phone redaction. No submissions or commits.
- Review validation: backend answer/bridge/career tests **107 passed, 1 skipped** (offline geography
  dependency unavailable); extension typecheck/build pass and in-process tests **7 passed**. Full
  extension suite **7 passed, 33 failed at fixture startup** (`listen EPERM` in this sandbox).
  Automatic approval review rejected the unsandboxed test request (`approval request failed`). Browser
  acceptance remains unverified. `graphify update .` and `git diff --check` pass.
- 2026-12-08: implemented the approved S3b screening-answer and enriched-entry plan in the worktree:
  context-derived scoped confirmations (country/application/intrinsic self-identification), conservative
  fact rules, one bounded approved-model survey batch, paired answer/save routes, private answer audit,
  language derivation and project metadata. Per-control verified writes and field-bound confirmations
  preserve user edits; partial date writes claim only changed endpoints. The panel runs
  flat → sections → fresh questions/options → answers → guarded choices → audit, with verified overrides,
  run/document/tab checks and cancellation. No submission is implemented.
- Validation is recorded in the handoff append below. Browser acceptance remains **unverified** in this
  sandbox (localhost fixture listener returns EPERM; escalation request rejected). Real offline dataset
  integration requires the new pinned dependencies; dependency download escalation was rejected.
- This implementation covers the approved file-by-file plan. The broader roadmap items below (job intake,
  mapping cache and application state table) remain separate slices; they were outside that approved plan.

- `career/jobs.py`:
  - URL → ATS detection → public API (D6) or JSON-LD fallback;
  - normalised `Job` with a dedup key: canonical URL, plus a hash of company, title and location;
  - open/closed status.
- The Greenhouse `questions=true` endpoint gives form questions without parsing the page.
- Screening answers and cover letter from facts: one batch call per form step, with the same checks
  as S1.
- Mapping cache (L2): field signature (label, type, section, ATS) → profile key, written only after
  the user confirms.
- An `applications` table with the state machine `DISCOVERED → PREPARING → FILLING → READY →
  SUBMITTED` (receipt only), plus `WAITING_USER`, `BLOCKED`, `FAILED`, `OUTREACH_REQUIRED`.

### S3c — Generic screening forms and private captures (implementation, acceptance pending)

- Round 4 (2026-12-09): nested Basic Information labels resolve through S2; screening questions
  exclude S3a section containers/entries. React-select retains observed values while search hides
  them, protects search text even when it equals the selection, and invalidates cleared commitments.
  Corrected the Fill test's real-library CSS selector. Dependencies installed by the head agent;
  lockfile regenerated. Typecheck, test build and 19 in-process checks pass; browser rerun pending.
- Review follow-up (2026-12-09): question-label candidates and sibling fallbacks now share bounded
  widget-announcement exclusions. Plain ARIA inputs read committed values while retaining separate
  protection for user search text; listbox buttons share discovery, ARIA ownership and Escape cleanup.
  Availability facts require an affirmative, unconditional weekly commitment question and sufficient
  profile capacity; negative/compound questions stay unanswered. Added real-widget label invariance
  assertions, a plain-input/listbox-button fixture, user-input regressions and 18 backend cases.
- Review validation: backend answer/bridge/career/snapshot gate **177 passed**. Extension typecheck
  and production build pass in a temporary copy without changing checkout dependency directories;
  direct extension tests **25 passed / 59 failed at sandbox listener/browser startup**. The plain-input
  readback unit check passes. `npm test` stops at the missing react-select bundle; offline `npm ci`
  fails. Registry access is unavailable, and automatic approval review rejected dependency resolution
  and the outside-sandbox browser run (`approval request failed`). Lockfile regeneration and the real
  browser/private-corpus gates remain undone; this is not acceptance. No private corpus was supplied.

- 2026-12-09: complete numbered-question resolution, text/number questions, actual form-owned radio
  grouping and DOM ordering; shared react-select/UD/atsx/ant widget families with committed readback,
  unambiguous popup ownership and fresh widget-state exclusions from job context. User values remain
  protected even for confirmed inline actions; real context changes retain stale rejection.
- One Fill pipeline with counted Needs you, Check these and collapsed Filled groups; inline option,
  multi-choice and bounded text answers verify the page write before remembrance. New unclassified
  confirmations reuse exact question/options across forms; classified and legacy scopes stay intact.
  Affirmative weekly availability is deterministic; missing facts never become model guesses.
- Paired private snapshot route: immediate/three-second capture with cancellation/navigation guards,
  DOM cloning and credential-field scrubbing, HTML UTF-8 and streamed JSON limits, mode-600 exclusive
  UTC-named storage, no-follow directory traversal and privacy-filtered audit. React harnesses and
  private captures are ignored, and React stays outside production bundles.
- Validation: backend gate **159 passed**; extension typecheck/production build pass; **24 in-process
  checks passed**. The direct full extension suite reported **24 passed / 50 failed at sandbox
  listener/browser startup**. Full browser acceptance and private corpus gate remain unverified. Sandbox fixture
  listeners return EPERM; automatic approval review rejected the outside-sandbox run. Registry access
  failed and dependency-resolution escalation was rejected, so react-select is unavailable and the
  lockfile must still be regenerated. No production storage, private corpus, model configuration,
  sticky focus or fixture HTML was changed. No commit.

### S4 — Career workspace
Desktop view: jobs, applications, CV versions with diff, profile questions, HR-outreach drafts.
Notifications use the existing channels.

### S5 — Discovery and ranking
- Scheduled polling of chosen companies' ATS boards, through harness timers as scheduled research
  already does.
- Hard filters in code (location, seniority, visa), then explainable fit: must-have covered or
  missing, with the evidence.
- Research on the company for shortlisted jobs, using the research engine at quick depth.
- Taken from ApplyCrew (reviewed 2026-12-08; it reads LinkedIn/Duunitori alert emails with one LLM
  call per email, keeps an Excel tracker):
  - job-alert emails as a source: read-only Gmail OAuth, processed-message ids, link-preserving
    email-to-text, canonical job ids (LinkedIn job id, else host+path), dedup before any fetch;
  - a language-requirement check with the deciding sentence quoted (Yes / Nice to have / No /
    Unknown), generalised to any language (Korean for Korea jobs, Vietnamese for Vietnam jobs) and
    to the other hard filters (seniority, years, work authorization);
  - user-edited tracker columns (status, notes) never overwritten by a later scan.
  Not taken: an LLM call per email (source-specific parsers first, the model only for ambiguous
  jobs), `requests` with a fake user agent as the JD fetcher (typed fetch outcomes instead: ok,
  login wall, captcha, too short; short text is never a JD), Excel as the store (SQLite, Excel export).

### S6 — Review and submit
- Multi-step forms (Workday).
- Submit only on the user's click, with the receipt checked.
- Reconcile before any retry (no double submission).
- Policy-based autonomy stays later, behind a dry run, limits and a kill switch.

## 4. Harness work packages

| # | Work | When | Where |
|---|---|---|---|
| H1 | **Done 2026-12-08** (run 20261208-220832, merged, 236 tests). Reliability fixes from §1, each with a regression test: <ul><li>validate verdicts against the schema; treat `{}`, missing `verdict` or `result.ok=False` as revise;</li><li>check executor `ok` and fail on a no-change round;</li><li>"no test command" is reported, not silently passed;</li><li>lease heartbeat for long handlers, and `finish` checks the owner;</li><li>idempotent push → PR;</li><li>remove or implement the documented sandbox and `task` tool.</li></ul> | now (independent of career) | Agent-Harness |
| H2 | **Done with H1.** Concurrency tests: several claimers, lease expiry mid-handler, approval races. | with H1 | Agent-Harness |
| H3 | Async-friendly API: an `AsyncWorker` that wraps the sync core in threads, without rewriting it. | when Aya's task worker moves to the harness (not before S5) | Agent-Harness |
| H4 | Fan-out/fan-in with bounded concurrency and child budgets. This is the research runner's pattern made generic. | when S5 needs several job pipelines at once | Agent-Harness, then Aya |
| H6 | Verification gate, from the 100x skill's method (reviewed 2026-12-08): for logic-heavy blocks (leases, approvals, the form reconciler) state the six properties (state, transitions, pre/postconditions, invariants, liveness), check them with a small model over the real functions, record them in a ledger that goes stale when the code changes. The 100x orchestrator itself is not adopted (it competes with `ah` and spends judge rounds); its `prove-it` skill is in `.agents/skills`. | after S3b | Agent-Harness |
| H5 | Declarative workflows (trigger, tool, agent, browser, wait, approval, foreach). | after S6 shows repeated shapes | later |

Aya keeps its domain logic: research cards and coverage, RAG and evidence validation, memory and
career. Migration is one capability at a time, with Aya's regression gates before and after.

## 5. Security model (career and browser)

- Page content and job text are untrusted data. They are wrapped as data in prompts and can never
  start an action.
- An action needs a pairing token, the origin of the tab the user activated, a fresh `stateVersion`
  and a known element.
- Upload is limited to CV artifacts registered for that application (id + sha256). There is no path
  access.
- Never send passwords, OTPs, cookies or contact details to a model.
- Submit, message or email: user click only (S6), with an audit entry.
- HR outreach is draft-only.

## 6. Acceptance targets (measured, not assumed)

| Metric | Target |
|---|---|
| Fabricated facts in tailored CVs (fixture postings, judged) | 0 |
| Standard field precision / coverage on fixtures | ≥ 98% / ≥ 90% |
| Model calls for a form of standard fields | 0 |
| Overwrites of user input; wrong-job CV uploads; unauthorised submits | 0 |
| Tailoring latency | ≤ 120 s, 3 calls |
| Existing Aya and harness test suites | pass |
