import assert from "node:assert/strict";
import { join } from "node:path";
import { after, before, beforeEach, test } from "node:test";
import { chromium } from "playwright-core";
import { blockExternal, chromiumPath, ROOT, startServer } from "./helpers.mjs";

let browser, srv, page;
before(async () => {
  srv = await startServer();
  browser = await chromium.launch({ executablePath: chromiumPath(), headless: true });
});
after(async () => { await browser?.close(); srv?.server.close(); });
beforeEach(async () => {
  await page?.close(); page = await browser.newPage();
  await blockExternal(page, srv.base);
  await page.goto(`${srv.base}/fixtures/aria-widgets.html`);
  await page.addScriptTag({ path: join(ROOT, "dist/content.js") });
});
const call = (m) => page.evaluate((message) => window.__ayaForm.handle(message), m);
async function read(index) {
  const scan = await call({ type: "scan-questions" });
  return call({ type: "read-options", ref: scan[index].ref });
}

test("plain ARIA input and listbox button discover, commit, close, and preserve context", async () => {
  const scan = await call({ type: "scan-questions" });
  assert.deepEqual(scan.map((q) => q.question), ["Which work arrangement do you prefer?", "Which project area interests you?"]);
  const context = await call({ type: "job-context" });
  assert.ok(context.job.text.includes("Applications close in October."), "unrelated live regions remain context");
  for (const [index, options, answer] of [[0, ["Alpha", "Beta"], "Beta"], [1, ["Research", "Design"], "Design"]]) {
    const q = await read(index);
    assert.deepEqual(q.options, options);
    assert.deepEqual(q.current, []);
    assert.deepEqual(await call({ type: "job-context" }), context);
    assert.deepEqual(await call({ type: "choose", question: q, answer: [answer], context }), { ok: true, reason: "verified" });
    assert.deepEqual((await read(index)).current, [answer]);
    assert.deepEqual(await call({ type: "job-context" }), context);
    assert.equal(await page.locator("[role=listbox]:visible").count(), 0);
  }
  assert.equal(await page.inputValue("#aria-input"), "Beta");
  assert.equal(await page.locator("#aria-button").textContent(), "Design");
  assert.equal(await page.evaluate(() => window.__submitCount), 0);
});

for (const index of [0, 1]) {
  test(`existing user value on ARIA widget ${index} cannot be replaced even with confirmation`, async () => {
    const context = await call({ type: "job-context" });
    // The fixture intentionally omits type=button to exercise Aya's submit suppression above.
    await page.evaluate(() => { document.getElementById("aria-button").type = "button"; });
    await page.click(index ? "#aria-button" : "#aria-input");
    await page.locator(index ? "#button-options [role=option]" : "#input-options [role=option]").first().click();
    const q = await read(index);
    assert.deepEqual(q.current, [index ? "Research" : "Alpha"]);
    const result = await call({ type: "choose", question: q, answer: [index ? "Design" : "Beta"], context, confirmed: true });
    assert.equal(result.reason, "user_value");
    assert.deepEqual((await read(index)).current, q.current);
    assert.equal(await page.evaluate(() => window.__submitCount), 0);
  });
}

test("expanded input search and activedescendant are not commitments and remain protected", async () => {
  const context = await call({ type: "job-context" });
  await page.fill("#aria-input", "Al");
  const q = (await call({ type: "scan-questions" }))[0];
  assert.deepEqual(q.current, []);
  assert.equal(await page.getAttribute("#aria-input", "aria-activedescendant"), "input-alpha");
  assert.equal((await call({ type: "choose", question: q, answer: ["Beta"], context })).reason, "user_value");
  assert.equal(await page.inputValue("#aria-input"), "Al");
  assert.deepEqual(await call({ type: "job-context" }), context);
});

for (const value of ["Alpha", "Selectivity", "Choose"]) {
  test(`collapsed input value ${value} reads back and survives option discovery`, async () => {
    await page.evaluate((value) => { document.getElementById("aria-input").value = value; }, value);
    const context = await call({ type: "job-context" }), q = await read(0);
    assert.deepEqual(q.current, [value]);
    assert.equal((await call({ type: "choose", question: q, answer: ["Beta"], context })).reason, "user_value");
    assert.equal(await page.inputValue("#aria-input"), value);
  });
}

test("typing a search after an Aya selection revokes permission to replace the input", async () => {
  const context = await call({ type: "job-context" }), q = await read(0);
  assert.equal((await call({ type: "choose", question: q, answer: ["Beta"], context })).reason, "verified");
  await page.fill("#aria-input", "Al");
  const pending = (await call({ type: "scan-questions" }))[0];
  assert.deepEqual(pending.current, []);
  assert.equal((await call({ type: "choose", question: pending, answer: ["Alpha"], context, confirmed: true })).reason, "user_value");
  assert.equal(await page.inputValue("#aria-input"), "Al");
});
