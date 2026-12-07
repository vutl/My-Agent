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

- **Scan page**: lists the fields. Each field shows the profile key it maps to, or "you fill this" with
  the reason (a screening question, someone else's details, an unknown field). In the page, orange
  means still empty, green means filled and red means the page reports an error.
- **Fill form**: fills every matched empty field and uploads the selected CV. The tailored CV for the
  company in the page title is preselected; otherwise the master CV.
- **Fill** / **Upload CV** on a row: that field only.

Every action is recorded in `data/browser/audit.jsonl` (field, outcome, CV sha256; never the values).

## How it works

- `src/form/scan.ts`: visible fields with labels (aria, `<label>`, nearby text, legends), section,
  options, owner (`empty`, `aya`, `user`); stable refs; diffs between scans.
- `src/form/resolve.ts`: deterministic mapping to profile keys (`src/keys.json`) in English,
  Vietnamese and Korean. No model call.
- `src/form/act.ts`: fill, select, check, upload with preconditions (field still there, visible, not
  the user's) and postconditions (value read back after the page's handlers, validation message).
- The content script is injected only when you press Scan or Fill, and answers only Aya's own pages.
  The pairing token stays in the extension; pages never see it.
- Not yet: forms inside a cross-origin iframe (open the iframe URL directly), custom dropdown widgets
  (react-select), screening answers and cover letters (S3), multi-step forms (S6).

## Tests

```bash
npm test     # builds, then fixture tests and an end-to-end run of the unpacked extension
```

Uses the Chromium that Playwright installed (`~/Library/Caches/ms-playwright`), or `CHROMIUM_PATH`.
Fixtures in `fixtures/` are modelled on Greenhouse, Lever and Ashby forms, a Vietnamese/Korean form,
and a hostile page (instructions in labels, honeypots, a password field, references, a cross-origin iframe).
