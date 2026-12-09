import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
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
  await page.goto(`${srv.base}/fixtures/micro1.html`);
  await page.addScriptTag({ path: join(ROOT, "dist/content.js") });
});
const call = (m) => page.evaluate((message) => window.__ayaForm.handle(message), m);
async function mount(options = {}) {
  await page.addScriptTag({ path: join(ROOT, ".test-bundle/react-select.js") });
  await page.evaluate((options) => window.mountReactSelect(options), options);
}
async function read(index) {
  const all = await call({ type: "scan-questions" });
  return call({ type: "read-options", ref: all[index].ref });
}

test("unchanged capture yields all eight complete questions in document order", async () => {
  const scan = await call({ type: "scan-questions" });
  assert.deepEqual(scan.map(({ question, kind, options }) => ({ question, kind, options })),
    JSON.parse(readFileSync(join(ROOT, "fixtures/micro1.expect.json"))));
  assert.equal(scan[0].kind, "text"); assert.equal(scan[0].input, "number");
  assert.deepEqual(scan[0].options, []); assert.equal(scan[0].multi, false);
  assert.deepEqual((await call({ type: "read-options", ref: scan[0].ref })).options, []);
});

test("live React labels split into text nodes (\"Q\", \"2\", \".\") still give the plain question", async () => {
  // Seen on the live site 2026-12-09: a saved capture merges these nodes, the live DOM does not.
  await page.evaluate(() => {
    for (const label of document.querySelectorAll("form label")) {
      const first = label.firstChild;
      const match = first?.nodeType === Node.TEXT_NODE && /^\s*Q(\d+)\.\s*$/.exec(first.textContent);
      if (!match) continue;
      first.replaceWith(document.createTextNode("Q"), document.createTextNode(match[1]), document.createTextNode("."));
    }
  });
  const scan = await call({ type: "scan-questions" });
  assert.deepEqual(scan.map(({ question, kind, options }) => ({ question, kind, options })),
    JSON.parse(readFileSync(join(ROOT, "fixtures/micro1.expect.json"))));
});

test("numeric text is constrained, verified, and remains protected after a user edit", async () => {
  const q = await read(0), context = await call({ type: "job-context" });
  for (const answer of ["1000", "NaN", "", "1.5", " "]) {
    assert.equal((await call({ type: "choose", question: q, answer: [answer], context })).reason, "invalid_value");
    assert.equal(await page.inputValue("input[type=number]"), "");
  }
  assert.equal((await call({ type: "choose", question: q, answer: ["25"], context })).reason, "verified");
  assert.equal(await page.inputValue("input[type=number]"), "25");
  await page.fill("input[type=number]", "30");
  const edited = await read(0);
  assert.equal((await call({ type: "choose", question: edited, answer: ["25"], context, confirmed: true })).reason, "user_value");
});

for (const settings of [{}, { prefix: "other-picker", portal: true }, { cssOnly: true, portal: true },
  { prefix: "many", multi: true, portal: true }, { cssOnly: true, multi: true, portal: true }]) {
  test(`real react-select preserves job context through open/search/commit/cleanup: ${JSON.stringify(settings)}`, async () => {
    await mount(settings);
    const context = await call({ type: "job-context" });
    const label = "Which ChatGPT plan are you currently on?";
    assert.ok(context.job.text.includes(label), "question labels are job context");
    const before = (await call({ type: "scan-questions" }))[3];
    assert.equal(before.question, label);
    const input = page.locator("input[role=combobox]").first();
    await input.click();
    assert.equal((await call({ type: "scan-questions" }))[3].question, label);
    assert.deepEqual(await call({ type: "job-context" }), context);
    await input.fill("Pl");
    assert.deepEqual(await call({ type: "job-context" }), context);
    await page.keyboard.press("Escape"); await input.blur();
    const q = await read(3);
    assert.equal(q.question, label, "opening the menu must preserve the question label");
    assert.equal((await call({ type: "scan-questions" }))[3].question, label, "cleanup must preserve the question label");
    assert.deepEqual(q.options, ["I don’t have one", "Free", "Plus", "Go", "Pro"]);
    assert.equal(q.multi, !!settings.multi);
    assert.deepEqual(q.current, []);
    assert.deepEqual(await call({ type: "job-context" }), context);
    const answer = settings.multi ? ["Plus", "Pro"] : ["Plus"];
    assert.equal((await call({ type: "choose", question: q, answer, context })).reason, "verified");
    assert.deepEqual((await read(3)).current, answer);
    assert.deepEqual(await call({ type: "job-context" }), context);
    await page.waitForTimeout(100); // upstream live-region update after focus/selection
    assert.deepEqual(await call({ type: "job-context" }), context);
    const second = await read(4);
    assert.deepEqual(second.options, ["Yes", "No, but I can create one before Monday", "No"]);
    assert.equal((await call({ type: "choose", question: second, answer: ["No, but I can create one before Monday"], context })).reason, "verified");
    const sixth = await read(5);
    assert.deepEqual(sixth.options, ["yes", "no"]);
    assert.equal((await call({ type: "choose", question: sixth, answer: ["no"], context })).reason, "verified");
    assert.deepEqual(await call({ type: "job-context" }), context);
    assert.equal(await page.locator("[role=listbox]").count(), 0);
    assert.ok(!/Select an option|Plus|Pro,|option .*selected|results available|Pl\b/.test(context.job.text));
  });
}

test("real react-select edits are user-owned even with confirmed and open focused options are not committed", async () => {
  await mount();
  const context = await call({ type: "job-context" });
  await page.locator("input[role=combobox]").first().click();
  await page.keyboard.press("ArrowDown");
  const q = await read(3);
  assert.deepEqual(q.current, []);
  await page.locator("input[role=combobox]").first().click();
  await page.getByRole("option", { name: "Plus", exact: true }).click();
  const edited = await read(3);
  assert.deepEqual(edited.current, ["Plus"]);
  assert.equal((await call({ type: "choose", question: edited, answer: ["Pro"], context, confirmed: true })).reason, "user_value");
  assert.deepEqual((await read(3)).current, ["Plus"]);
});

test("react-select search after an Aya selection remains user-owned input", async () => {
  await mount();
  const context = await call({ type: "job-context" }), q = await read(3);
  assert.equal((await call({ type: "choose", question: q, answer: ["Plus"], context })).reason, "verified");
  const input = page.locator("input[role=combobox]").first();
  await input.fill("Pr");
  const pending = (await call({ type: "scan-questions" }))[3];
  assert.deepEqual(pending.current, ["Plus"]);
  assert.equal((await call({ type: "choose", question: pending, answer: ["Pro"], context, confirmed: true })).reason, "user_value");
  assert.equal(await input.inputValue(), "Pr");
  assert.deepEqual(await call({ type: "job-context" }), context);
  await input.fill("Plus");
  const matching = (await call({ type: "scan-questions" }))[3];
  assert.deepEqual(matching.current, ["Plus"]);
  // Typed search filters the menu to "Plus", so either refusal is correct; what matters is no write.
  assert.ok(["user_value", "no_matching_option"].includes((await call({ type: "choose", question: matching, answer: ["Pro"], context, confirmed: true })).reason));
  assert.equal(await input.inputValue(), "Plus", "even search text matching the old selection belongs to the user");
  await input.fill("");
  await page.locator(".react-select__clear-indicator").first().click();
  assert.deepEqual((await call({ type: "scan-questions" }))[3].current, [], "clearing invalidates the cached commitment");
});

for (const change of ["prose", "title", "posting", "url"]) {
  test(`actual ${change} changes still reject the original context`, async () => {
    await mount(); const context = await call({ type: "job-context" }), q = await read(3);
    await page.evaluate((change) => {
      if (change === "title") document.title = "Another job";
      if (change === "prose") document.body.prepend(Object.assign(document.createElement("p"), { textContent: "New responsibilities" }));
      if (change === "posting") {
        const script = document.createElement("script"); script.type = "application/ld+json";
        script.textContent = JSON.stringify({ "@type": "JobPosting", identifier: { value: "other" } }); document.head.append(script);
      }
      if (change === "url") history.pushState({}, "", "?job=other");
    }, change);
    assert.equal((await call({ type: "choose", question: q, answer: ["Plus"], context })).reason, "stale");
    assert.deepEqual((await read(3)).current, []);
  });
}
