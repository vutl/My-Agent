# Aya application helper (Chrome extension)

Fills job application forms in your own Chrome from your Aya career profile and uploads the CV Aya made
for the job. It fills empty fields only, never overwrites what you typed, and never submits.

## Install (unpacked)

```bash
cd apps/browser-extension
npm install
npm run build                      # writes dist/
```

Chrome → `chrome://extensions` → Developer mode → **Load unpacked** → choose `apps/browser-extension/dist`.

## Pair with Aya

The backend (`:7777`) must be running. Print the pairing token (created on first use, stored in
`data/browser/pairing.json`, mode 600):

```bash
cd backend && .venv/bin/python -m app.browser.pairing            # --rotate for a new token
```

Click the Aya toolbar button → the side panel opens → **Connection** → paste the token → **Save and connect**.

## Use

Open an application form, then in the side panel:

- **Fill**: injects the content script, scans, fills matched empty fields and repeatable sections,
  discovers screening questions, and applies facts, confirmed answers and clearly marked guesses.
  The tailored CV matching the page is preselected; your explicit CV selection is retained.
- **Needs you** contains unanswered questions and failed fields. Answer with option buttons or a
  bounded text/number input; multiple choices have toggles and an explicit apply action.
- **Check these** contains Aya's guesses with **Change**. **Filled** starts collapsed. Inline answers
  are written through the normal ownership guards and saved only after committed-value readback.
- Long-form drafts are labelled **Draft — check before submitting**, with a preview, Aya's reason and
  sources. **Looks good — save for this job** saves what the field holds now, for this job only.
  Unsure answers (`suggest`) are never written during Fill: they wait in **Needs you** with **Apply**.
- **Send page to Aya** captures immediately or after three seconds. Cancel remains available, and
  navigation cancels the capture. Delayed capture leaves open page menus untouched.

Every action is recorded in `data/browser/audit.jsonl` (field, outcome, CV sha256; never the values).

## How it works

- `src/form/scan.ts`: visible fields with labels (aria, `<label>`, nearby text, legends), section,
  options, owner (`empty`, `aya`, `user`); stable refs; diffs between scans.
- `src/form/resolve.ts`: deterministic mapping to profile keys (`src/keys.json`) in English,
  Vietnamese and Korean. No model call.
- `src/form/act.ts`: fill, select, check, upload with preconditions (field still there, visible, not
  the user's) and postconditions (value read back after the page's handlers, validation message).
- The content script is injected only when you press Fill or Send page to Aya, and answers only Aya's own pages.
  The pairing token stays in the extension; pages never see it.
- Screening choices now use the S3b pass described below, including supported custom dropdowns.
- Not yet: forms inside a cross-origin iframe (open it directly), arbitrary custom widgets, cover
  letters and multi-step forms (S6).

## Tests

```bash
npm test     # builds, then fixture tests and an end-to-end run of the unpacked extension
```

Uses the Chromium that Playwright installed (`~/Library/Caches/ms-playwright`), or `CHROMIUM_PATH`.
Fixtures in `fixtures/` are modelled on Greenhouse, Lever and Ashby forms, a Vietnamese/Korean form,
and a hostile page (instructions in labels, honeypots, a password field, references, a cross-origin iframe).

## Screening questions and saved choices (S3b)

Fill runs flat fields, repeatable sections, a fresh question/options scan, then a bounded
answer request. When a pass changes values, Fill scans again and processes only newly available
field/question refs, up to three passes total; counts include all passes. Equal profile values count
as already set without changing ownership or firing input events. Grouped results show `fact`, `saved`, `none`, or **Aya’s guess — check**, plus
the actual application result. Review every choice. **Apply and save** applies an explicit override,
verifies the whole selection, then persists it. A persistence failure is reported separately.
No handler submits the form; submit suppression is scoped to Aya's widget clicks.
Cancel stays available throughout the panel action, including while Aya is waiting for answers.

- Per-control last verified writes protect later user edits, including proficiency, project roles,
  dates and URLs. A replacement tick is bound to the displayed control and values. Replaced DOM
  controls lose authority. Partial date writes claim only the endpoint actually changed.
- Authorization confirmations apply only to a resolved country. Citizenship or explicit applicable
  authorization may establish work eligibility; residence and a student visa do not. Conflicting or
  ambiguous locations stay unresolved. Authorization prose must be a complete affirmative statement
  about the applicant and that country; negation, uncertainty and third-party statements stay `none`.
  Offline datasets: `countryinfo==0.1.2` (country aliases and
  demonyms), `geonamescache==3.0.0` (exact city/alternate-name lookup, substring search disabled).
  Missing datasets leave authorization unresolved.
- Referral, availability and surveys are scoped to the application origin
  and posting ID, or a conservative canonical URL plus job fingerprint. Tracking parameters and
  fragments are dropped; job parameters remain. Without structured job data, a distinct job URL plus
  page title and stable visible text identifies the application; generic application pages remain
  unresolved. Only recognized intrinsic self-identification questions (including “What term best
  describes your gender identity?”) may use profile-wide confirmations. Changed relevant facts
  invalidate saved reuse. Agreement surveys about the job information can receive a guess when
  their meaning and agreement scale establish a subjective question; factual statements stay blocked.
- New inline confirmations of unclassified questions are remembered by the exact normalized question
  and sorted options across forms (including text answers with empty options). Negation, changed
  wording/options and cardinality changes prevent reuse. Older unclassified records keep their
  application scope. Unknown context and legacy/unscoped records require confirmation. The versioned
  `<data_dir>/career/answers.json` contains scoped records under full-question/sorted-option keys;
  confirmations use a process lock and atomic mode-600 replacement.
- The paired `/browser/answers` and `/browser/answers/save` routes derive scope themselves. The model
  receives bounded data without contact details, through 9router using `cx/gpt-6.1-sol`; unavailable
  options are discarded. Missing factual evidence never goes to the model. Answer audit contains
  generated refs and fixed outcome/reason codes, without labels, choices or model prose.
- Native selects/radios and ARIA/atsx/ud/ant pickers use independent question refs. Option discovery
  selects nothing, and dropdowns close in `finally`. Tab, document, run, context, option and current
  value checks reject stale work after cancellation, navigation or edits.
- JobPosting JSON-LD supplies job identity where present; otherwise page title and about 2,000 visible
  text characters are captured without widget values or known contacts. `job-context` accepts a
  supplied same-origin endpoint (also supported via `data-job-endpoint`), using same-origin credentials.
  On `/resume/<jobId>/apply`, it derives `/api/v1/job/posts/<jobId>?portal_type=6&with_recommend=false`
  and reads `data.job_post_detail.title` and `city_info.en_name`. Posting IDs retain their exact text,
  including numeric IDs. See this [recorded request contract](https://urlscan.io/result/d76a1bdb-e4aa-49fe-97e4-4516147c90e5).
  The backend never fetches caller-supplied page URLs. See [Chrome network request rules](https://developer.chrome.com/docs/extensions/develop/concepts/network-requests).

Languages are derived without changing the profile. An explicit nonempty `languages` list takes
precedence; otherwise usable certificates enrich legacy language skills. The contract includes
`level`, `evidence`, `source` and ordered `proficiency_candidates`. Self-identification and study mode
are private application facts and are excluded from CV rendering. Project metadata uses the same
usable-status filter as other facts, including projects without bullets.
Both A1 and A2 try **Elementary** first; Limited working starts at B1. Alternative labels include
Basic, Conversational, Good, Near native and Mother tongue at their corresponding levels.

The TikTok fixture uses `.ud-formily-item` labels with full `title` attributes, `.ud__select` controls,
`.ud-formily-item-control` wrappers, `.ud__select__selector` triggers and
`.ud__select__selector__search__input` comboboxes (readonly for single choices). Dropdowns use
`.ud__select__dropdown` and `.ud__select__list__item > .ud__select__list__item__content`.
The `multiSelect` class establishes multiple choices, and those dropdowns persist across clicks.
`tests/job-context.test.mjs` checks URL-derived requests and response parsing in-process; DOM
interaction and panel acceptance still require the browser fixture tests.

| Certificate | Derivation |
|---|---|
| TOEIC total | Task rule: A1 ≥120, A2 ≥225, B1 ≥550, B2 ≥785, C1 ≥945; valid 10–990 in increments of 5. TOEIC 935 therefore proposes Professional working. |
| IELTS total | B1 ≥4, B2 ≥5.5, C1 ≥7, C2 ≥8.5; valid half bands through 9. |
| Legacy TOEFL iBT total | A2 ≥31, B1 ≥42, B2 ≥72, C1 ≥95, C2 ≥114; max 120. Section-only scores are not totals. |
| Current TOEFL iBT | Explicit 1–6 scale: A1 ≥1, A2 ≥2, B1 ≥3, B2 ≥4, C1 ≥5, C2 =6. A bare 1–6 score has unknown scale. |
| DELF/DALF | Retain the stated CEFR level. |
| TOPIK | Levels 1–6 map A1–C2. |
| JLPT | Passed N5 → A1, N4 → A2; N3 95–103 → A2 / ≥104 → B1; N2 90–111 → B1 / ≥112 → B2; N1 100–141 → B2 / ≥142 → C1. A claimed pass without a total uses its lowest supported band. |
| HSK | The publisher's six-level edition maps 1–6 to A1–C2 only when that edition is established. Unknown editions remain unlevelled. |

TOEIC total thresholds are this task's derivation rule: [ETS publishes section thresholds](https://www.ets.org/pdfs/toeic/toeic-mapping-cefr-reference.pdf),
which do not guarantee a CEFR result from a total. References: [IELTS comparison](https://ielts.org/news-and-insights/finding-the-right-english-proficiency-test-for-you),
[ETS TOEFL scoring](https://www.ets.org/toefl/test-takers/ibt/scores/understand-scores.htm.html),
[ETS current CEFR scale](https://www.ets.org/toefl/institutions/ibt/score-scale-update.html),
[DELF/DALF](https://www.france-education-international.fr/hub/diplomes-tests?langue=fr),
[TOPIK](https://www.kref.or.jp/topik/about/cefr/),
[Japan Foundation JLPT bands](https://www.jpf.go.jp/e/project/japanese/teach/tsushin/news/202601.html),
[HSK syllabus](https://download.chinesetest.cn/newhsk-site/Syllabus/H1_DG.pdf).

Regression tests use invented applicants, temporary profile/workspace paths, mocked models and local
fixtures only. The geography unit tests inject an offline dataset interface; the real-data integration
check requires the two pinned dependencies. Run:

```bash
cd backend
PYTHONPATH=.. .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_browser_bridge.py tests/test_browser_answers.py tests/test_career.py
cd ../apps/browser-extension
npm run typecheck && npm test
```

## S3c — Generic questions and private captures

Question discovery preserves complete wording, strips anchored numbering, and returns text/number,
select, radio and custom questions in document order. React-select v5 uses the same family ownership
for opening, committed-value readback, popup cleanup and job-context exclusions. Placeholder, search,
selection, portal and sibling announcement changes do not become job context; actual prose, title,
posting and URL changes remain stale. Explicit confirmation cannot overwrite a user's value.
Question labels also exclude widget-owned announcements. Plain ARIA inputs read their values,
distinguish open search text from committed selections, and protect nonempty user input. Unclassed
`button[aria-haspopup=listbox]` controls share discovery, popup ownership, readback and cleanup.
Weekly-hours answers require both an affirmative, unconditional commitment question and explicit
affirmative availability; negative/compound questions and missing, negated, conflicting or insufficient
evidence stay unanswered and never reach the subjective model.

## S3f — Screening answers that reason (extension side)

Questions now carry `input` (`text`/`number`/`textarea`), and for text kinds only the placeholder and
the field's own limits (`maxlength` clamped to 500, or 5,000 for textareas; `minlength`; number
`step`/`min`/`max`). Any kind may carry `helper` (aria-describedby targets except widget placeholders,
live regions and reported errors, plus short wrapper text and counters, ≤500) and `required: true`
(attribute, ARIA, or a star/"(required)" mark on its label). The job context gains `description`, the
JobPosting description as plain text from an inert document (≤4,000); `text` is unchanged. Contact
redaction keeps dates and year ranges. Each answers request sends `features: ["reasoning"]` and the
earlier passes' answers as read-only `answered` context (drafts and long text only as `[draft]`); a
Fill makes one answers call per pass that finds new questions. A 422 from an older backend is retried
once in the old shape. Drafts and volatile answers are saved with `remember: "application"`; a save
refused for lack of a job identity is reported. Audit events add `draft` and `confidence`, never the
answer text. Contenteditable rich-text editors are out of scope for S3f (no corpus examples): they are
not discovered as questions.

Captures go only to the paired `/browser/snapshot` endpoint, never to a model. The extension clones
the DOM, removes scripts/noscripts/iframes, clears style blocks over 200 kB and password/hidden/file
values, and bounds HTML to 4,800,000 UTF-8 bytes. The serialized request and streamed backend body
are limited to 5,000,000 bytes, regardless of Content-Length. The server never fetches the URL.
Mode-600 files live under `<data_dir>/career/form-corpus/<sanitized-host>/<UTC timestamp>.html`;
the response is a relative path. Existing timestamps return 409; directory traversal and symlink
components are rejected. Audit contains only the capture action/outcome/time. Captures are private,
untrusted HTML and must never become repository fixtures or model input.

React, React DOM and react-select are devDependencies only. `npm test` builds their harness into the
ignored `.test-bundle/`, separate from the production `dist/`. Static corpus expectations live beside
sanitized fixtures, as ordered question arrays or `{ fields, questions }` objects. The details-step
fixture covers the upload block beside a disabled existing-file picker. `AYA_FORM_CORPUS=/absolute/private/corpus node --test tests/corpus.test.mjs`
also scans sibling expectations recursively; private capture scripts and external traffic are blocked.

Round 4 validation (2026-12-09): the head agent installed React dependencies and regenerated the
lockfile. Typecheck, `node build.mjs --test` and **19 in-process extension checks pass** in this checkout.
The head agent's browser run reported four failures before this round. Corrections cover nested S2
labels, repeatable-section exclusions and react-select committed readback during search; the Fill
test now matches the real library's class token instead of requiring it at the end of `class`.
The head agent will rerun browser acceptance outside this port-restricted sandbox. The previous
backend answer/bridge/career/snapshot gate passed **177 tests**; it was not rerun for these extension
changes. No private corpus was supplied.
