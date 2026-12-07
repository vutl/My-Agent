# Career Agent — requirements (Phase 0, 2026-12-07)

Source: the user's design discussion (job search, autofill, CV tailoring, later workflows), condensed
and checked against the code. Status: **done** (in main), **S2…S6** (planned slice, see PLAN.md),
**later** (kept in the architecture, not scheduled), **no** (will not build, with reason).

## Principles (apply to everything below)

| ID | Requirement | Status |
|---|---|---|
| NFR-01 | No model call for deterministic work (scan, fill known fields, upload, wait, dedupe, hard filters). | all slices |
| NFR-02 | No raw HTML or full screenshots as default model input; compact semantic state, diffs. | done (scan + diffs) |
| NFR-03 | Batch reasoning: unresolved fields of one form step go to the model in one call. | S3 |
| NFR-05 | Reuse confirmed field mappings (cache) so repeated forms need no model call. | S3 |
| NFR-08 | Profile, CVs and application history stay local (`data/career/`, `~/Aya/career/`); backed up encrypted. | done |
| NFR-09 | Audit trail for every side effect (fill, upload, submit, message). | done for fill/upload; submit S6 |
| NFR-10 | Human in the loop: review-and-submit first; policy-based autonomy later. | S6 / later |
| NFR-11 | No dependence on one ATS, site or model provider. | all |
| NFR-13 | Browser primitives usable from Aya and from MCP clients (Claude Code, Codex). | S2 (MCP later) |
| NFR-14 | Unit, fixture and acceptance tests; a feature is done when measured. | all |
| NFR-15 | Existing Aya quality (RAG, memory, research, chat latency) does not regress. | all |

## Career profile (PROF)

| ID | Requirement | Status |
|---|---|---|
| PROF-01..04 | Identity, contact, education, jobs, research, publications, projects, skills, preferences. | done (schema) |
| PROF-05 | Work authorization / visa per country. | schema done; user must fill |
| PROF-06 | Import from the user's CVs. | done (two CVs merged by hand; an importer for new CVs: S3) |
| PROF-07 | Suggest profile updates from memory, repositories, papers. | later (suggested facts exist: Aya, Agent-Harness) |
| PROF-08 | Every fact has a source and a status (`from_cv`, `confirmed`, `suggested`). | done |
| PROF-09 | Inferred facts never become usable without the user. | done (suggested facts are invisible to CVs) |
| PROF-11 | Send the model only what a task needs (no contact data to the CV planner). | done |

## CV tailoring (CV)

| ID | Requirement | Status |
|---|---|---|
| CV-01 | A master CV. | done (rendered from the profile in the user's resume layout) |
| CV-02..05 | Read the JD; select, order and reword facts toward it. | done |
| CV-06/07 | No invented skills, numbers, employers, titles; no strengthened claims. | done (code checks + verifier) |
| CV-08 | Keep the master CV's style. | done (Typst template follows the resume) |
| CV-09 | New file per job; master untouched. | done |
| CV-10 | PDF export (DOCX later). | done (PDF) |
| CV-11 | Page count, overflow, text extraction checks. | done (trims lowest bullets to fit) |
| CV-12 | Diff against the master. | done (summary/reworded/dropped list) |
| CV-13 | Cover letter. | S3 |
| CV-14 | Screening answers from facts. | S3 |
| CV-15 | Upload the right CV to the right form. | done (tailored CV for the page's company preselected; audit keeps id + sha256) |
| CV-16 | Keep the exact CV sent to each company. | done (per-job directory with meta) |

## Browser companion and autofill (EXT)

| ID | Requirement | Status |
|---|---|---|
| EXT-01..03 | Chrome extension on the user's own browser; detects forms; scans fields, labels, options, constraints. | done |
| EXT-04..06 | Suggest on focus/click (not hover inference); fill one field; fill the whole form. | done from the side panel (in-page focus chip: S3) |
| EXT-07 | Side panel: job, CV, questions, application. | minimal done (fields, CV choice) / S4 |
| EXT-08 | Map fields to profile keys. | rules done (EN/VI/KO); S3 (cache + model batch) |
| EXT-09/10 | Text, textarea, email, phone, radio, checkbox, select, date, file; custom dropdowns, autocomplete. | native done (date: no profile key yet); S3 (custom controls per ATS) |
| EXT-11/12 | Multi-step forms (Workday), fields that appear later. | S6 / diffs done |
| EXT-13..15 | Verify fills, read validation errors, never overwrite user input, highlight what is left. | done |
| EXT-16 | Learn mappings. | S3 |
| EXT-17 | No model call on hover, click or typing. | done (no model call at all in S2) |
| EXT-18 | Primitives usable without the career domain. | done (`src/form/` has no career code) |

## Jobs (JOB) and applications (APP, HR)

| ID | Requirement | Status |
|---|---|---|
| JOB-04/05 | Job from a URL: public ATS APIs (Greenhouse, Lever, Ashby), JSON-LD `JobPosting`, rendered page via the extension. | S3 |
| JOB-06/07 | One job schema; deduplicate across sources. | S3 |
| JOB-08 | Open / closed / unknown. | S3 |
| JOB-09..11 | Configurable filters; explainable fit (must-have vs nice-to-have). | S5 |
| JOB-12 | Company research for promising jobs (Aya's research engine). | S5 |
| JOB-13/14 | Store jobs; "send this page to Aya" from the extension. | S3 |
| JOB-01..03, 15 | Multi-source discovery on a schedule; official application links. | S5 (ATS boards of chosen companies) |
| JOB-02 | LinkedIn / Indeed / Jobright scraping. | **no**: their terms forbid scraping; the user's own captures of pages they open are allowed (JOB-14) |
| APP-01..06 | Open the portal, prepare CV and answers, fill, upload, step through, check. | S2/S3/S6 |
| APP-07 | The user submits (review and submit). | S6 |
| APP-08 | Policy-based automatic submission on permitted portals. | later |
| APP-09..13 | No submit with unverified fields; pause on login/CAPTCHA; resume; no duplicate submission; receipts. | S6 |
| APP-14/15 | Tracker, follow-ups, notifications. | S4/S6 |
| HR-01..07 | Detect email/Messenger/Zalo/LinkedIn contact jobs; draft message + CV; never send automatically. | S4 (draft only) |

## Later (kept possible, not scheduled)

- WF-01..10: declarative workflows (trigger, tool, agent, browser, condition, foreach, parallel, wait,
  approval), natural-language workflow creation, a visual editor.
- Facebook group jobs (user-captured posts first).
- External AI delegation for figures and cross-checks: through official APIs. Driving the consumer
  ChatGPT/Claude/Gemini web apps with automation is **no**: their terms forbid automated access.
