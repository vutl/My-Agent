// Repeatable sections on the TikTok Careers model: plan, add, fill (combobox search, month picker),
// confirm-before-overwrite, remove only when confirmed, and a second run that changes nothing.
import assert from "node:assert/strict";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { chromiumPath, ROOT, startServer } from "./helpers.mjs";

const DESIRED = {
  education: [
    { id: "edu-cau", school: "Chung Ang University", school_query: "Chung Ang University", degree_level: "Master's degree",
      field: "Computer Science", start: "2026-09", end: "present" },
    { id: "edu-hust", school: "Hanoi University of Science and Technology – Troy University (joint program)",
      school_query: "Hanoi University of Science and Technology", degree_level: "Bachelor's degree", field: "Computer Science",
      start: "2022-10", end: "2026-03" },
  ],
  work: [
    { id: "job-a", company: "Acme Lab", title: "Team Leader", start: "2024-08", end: "present", description: "- Built models\n- Wrote papers" },
    { id: "job-b", company: "Beta Corp", title: "AI Engineer", start: "2025-09", end: "2026-06", description: "- Shipped a voice assistant" },
  ],
  internship: [{ id: "job-c", company: "Gamma AI", title: "AI Engineer Internship", start: "2025-01", end: "2025-05", description: "- Built a chatbot" }],
  project: [{ id: "proj-x", name: "Aya", description: "- Local-first assistant" }],
  language: [{ id: "lang-english", language: "English" }, { id: "lang-french", language: "French" }],
};
// The same profile once the user has recorded an expected graduation for the ongoing degree.
const WITH_EXPECTED = { ...DESIRED, education: [{ ...DESIRED.education[0], expected_end: "2028-08" }, DESIRED.education[1]] };
const openPopups = () => page.evaluate(() => document.querySelectorAll(".atsx-date-picker-dropdown, .atsx-select-dropdown").length);

let browser, srv, page;
before(async () => {
  srv = await startServer();
  browser = await chromium.launch({ executablePath: chromiumPath(), headless: true });
  page = await browser.newPage();
  await page.goto(`${srv.base}/fixtures/tiktok.html`);
  await page.addScriptTag({ path: join(ROOT, "dist/content.js") });
});
after(async () => {
  await browser?.close();
  srv?.server.close();
});

const call = (message) => page.evaluate((m) => window.__ayaForm.handle(m), message);
const entries = (kind) => page.evaluate((k) => [...document.querySelectorAll(`[data-kind="${k}"] .resumeEditForm-item`)].map((entry) => ({
  text: [...entry.querySelectorAll("input:not(.atsx-date-picker-period-hidden-input), textarea")].map((i) => i.value),
  combos: [...entry.querySelectorAll("[role=combobox] .atsx-select-selection-selected-value")].map((c) => c.textContent),
  dates: [...entry.querySelectorAll(".atsx-date-picker-period-month-label-value")].map((d) => d.textContent),
})), kind);

test("plan: adds what is missing, asks before changing the site's prefilled values, reports extras", async () => {
  const plan = await call({ type: "plan-sections", desired: DESIRED });
  assert.equal(plan.adapter, "atsx");
  const by = Object.fromEntries(plan.items.map((item) => [item.id, item]));
  assert.equal(by["work:job-a"].action, "add");
  assert.equal(by["work:job-b"].action, "add");
  assert.equal(by["education:edu-cau"].action, "add");
  const hust = by["education:edu-hust"];                     // "Khoa Hanoi University" parsed by the site
  assert.equal(hust.action, "update");
  assert.equal(hust.auto, false);
  assert.deepEqual(hust.changes.map((c) => c.field).sort(), ["end", "school", "start"]);
  assert.equal(by["internship:job-c"].action, "add");
  assert.equal(plan.items.filter((item) => item.action === "extra").map((item) => item.label).sort().join("|"), "ABCD|Old Lab");
  assert.equal(by["language:lang-english"].action, "ok");
  assert.equal(by["language:lang-french"].action, "add");
});

test("apply (auto items only): adds and fills entries with text, combobox search and month picker", async () => {
  const plan = await call({ type: "plan-sections", desired: DESIRED });
  const auto = plan.items.filter((item) => item.auto && item.action !== "ok").map((item) => item.id);
  const { results } = await call({ type: "apply-sections", desired: DESIRED, ids: auto, confirmed: [] });
  // The education end picker has no Present: the start is set, the end left for the user, the picker
  // closed, and everything after it still runs (an open picker would swallow the next clicks).
  const cau = results.find((r) => r.id === "education:edu-cau");
  assert.equal(cau.outcome, "partial");
  assert.deepEqual(cau.fields.filter((f) => !f.ok), [{ field: "dates", ok: false, reason: "no_present_option" }]);
  assert.deepEqual(results.filter((r) => r.outcome !== "done" && r.id !== cau.id), [], JSON.stringify(results, null, 1));
  assert.equal(await openPopups(), 0);

  const work = await entries("career");
  assert.deepEqual(work.map((w) => w.text), [["Acme Lab", "Team Leader", "- Built models\n- Wrote papers"], ["Beta Corp", "AI Engineer", "- Shipped a voice assistant"]]);
  assert.deepEqual(work.map((w) => w.dates), [["2024-08", "Present"], ["2025-09", "2026-06"]]);
  const education = await entries("education");
  assert.deepEqual(education[0].combos, ["Khoa Hanoi University", "Bachelor's degree"]);      // untouched: not confirmed
  assert.deepEqual(education[0].dates, ["2022-09", "2026-06"]);
  assert.deepEqual(education[1].combos, ["Chung-Ang University", "Master's degree"]);       // found by "Chung"
  assert.deepEqual(education[1].text, ["", "Computer Science"]);
  assert.deepEqual(education[1].dates, ["2026-09", "YYYY-MM"]);
  const interns = await entries("internship");
  assert.equal(interns.length, 3);                                                          // extras kept
  assert.deepEqual(interns[2].text, ["Gamma AI", "AI Engineer Internship", "- Built a chatbot"]);
  assert.deepEqual((await entries("language")).map((l) => l.combos[0]), ["English", "French"]);
  assert.deepEqual((await entries("project"))[0].text, ["Aya", "- Local-first assistant"]);
  const prefilled = await page.inputValue("#name");
  assert.equal(prefilled, "Prefilled Name");                                                // flat fields are S2's job
});

test("an expected graduation date fills the end that has no Present option, and then counts as done", async () => {
  const plan = await call({ type: "plan-sections", desired: WITH_EXPECTED });
  const cau = plan.items.find((item) => item.id === "education:edu-cau");
  assert.equal(cau.action, "fill");
  const { results } = await call({ type: "apply-sections", desired: WITH_EXPECTED, ids: [cau.id], confirmed: [] });
  assert.equal(results[0].outcome, "done", JSON.stringify(results));
  assert.deepEqual((await entries("education"))[1].dates, ["2026-09", "2028-08"]);
  assert.equal(await openPopups(), 0);
  const again = await call({ type: "plan-sections", desired: DESIRED });        // "present" vs a future date: same
  assert.equal(again.items.find((item) => item.id === "education:edu-cau").action, "ok");
});

test("the resume upload under a class-titled 'Resume' block resolves to the CV, not to the old file's name", async () => {
  const scan = await call({ type: "scan" });
  const file = scan.fields.find((field) => field.kind === "file");
  assert.equal(file.key, "resume", JSON.stringify(file));
  assert.ok(!/TopCV/.test(file.label), file.label);
  const pdf = Buffer.from("%PDF-1.4\n%%EOF\n").toString("base64");
  const { results } = await call({ type: "upload", ref: file.ref, data: pdf, filename: "Aya_CV.pdf", mime: "application/pdf" });
  assert.equal(results[0].outcome, "filled", JSON.stringify(results));
  assert.equal(await page.evaluate(() => document.getElementById("resume-file").files[0].name), "Aya_CV.pdf");
});

test("confirmed items: overwrite the parsed education entry and remove one extra entry", async () => {
  const plan = await call({ type: "plan-sections", desired: DESIRED });
  const extra = plan.items.find((item) => item.action === "extra" && item.label === "ABCD");
  const ids = ["education:edu-hust", extra.id];
  const { results } = await call({ type: "apply-sections", desired: DESIRED, ids, confirmed: ids });
  assert.deepEqual(results.map((r) => r.outcome), ["done", "done"], JSON.stringify(results));
  const education = await entries("education");
  assert.deepEqual(education[0].combos, ["Hanoi University of Science and Technology", "Bachelor's degree"]);
  assert.deepEqual(education[0].dates, ["2022-10", "2026-03"]);
  assert.deepEqual((await entries("internship")).map((i) => i.text[0]), ["Old Lab", "Gamma AI"]);
});

test("an extra entry is never removed without confirmation, and a second run adds nothing", async () => {
  const plan = await call({ type: "plan-sections", desired: DESIRED });
  const extra = plan.items.find((item) => item.action === "extra");
  const { results } = await call({ type: "apply-sections", desired: DESIRED, ids: [extra.id], confirmed: [] });
  assert.equal(results[0].outcome, "skipped");
  assert.equal((await entries("internship")).length, 2);
  const again = await call({ type: "plan-sections", desired: DESIRED });
  const pending = again.items.filter((item) => !["ok", "extra"].includes(item.action));
  assert.deepEqual(pending, [], JSON.stringify(pending, null, 1));
});
