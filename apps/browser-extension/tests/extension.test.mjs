// End to end: the unpacked extension in Chromium, its side panel (opened as a tab) driving a fixture page
// against a mock Aya backend. Checks pairing, fill, CV upload, audit, and that nothing but /browser/* is called.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { blockExternal, chromiumPath, PDF, ROOT, startServer, TOKEN } from "./helpers.mjs";

let context, srv, profileDir, extensionId;

before(async () => {
  srv = await startServer();
  profileDir = mkdtempSync(join(tmpdir(), "aya-ext-"));
  const dist = join(ROOT, "dist");
  context = await chromium.launchPersistentContext(profileDir, {
    executablePath: chromiumPath(), headless: true,
    args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`],
  });
  await blockExternal(context, srv.base);
  let [worker] = context.serviceWorkers();
  worker ??= await context.waitForEvent("serviceworker");
  extensionId = new URL(worker.url()).host;
});
after(async () => {
  await context?.close();
  srv?.server.close();
  if (profileDir) rmSync(profileDir, { recursive: true, force: true });
});

async function panelFor(page) {
  const panel = await context.newPage();
  await panel.goto(`chrome-extension://${extensionId}/sidepanel.html`);
  const tabId = await panel.evaluate(async (url) => (await chrome.tabs.query({ url })).at(0)?.id, page.url().split("?")[0] + "*");
  await panel.goto(`chrome-extension://${extensionId}/sidepanel.html?tab=${tabId}`);
  return panel;
}

test("unpaired panel asks for the token and reads nothing", async () => {
  const page = await context.newPage();
  await page.goto(`${srv.base}/fixtures/greenhouse.html`);
  const panel = await panelFor(page);
  await panel.waitForFunction(() => document.getElementById("status").textContent.includes("pairing token"));
  await panel.fill("#backend", srv.base);
  await panel.fill("#token", "wrong-token");
  await panel.click("#save");
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Cannot reach Aya"));
  assert.ok(srv.requests.filter((p) => p === "/browser/profile-values").length === 0);
  await panel.close();
  await page.close();
});

test("paired panel fills a Greenhouse-style form, uploads the matching tailored CV and audits it", async () => {
  const page = await context.newPage();
  await page.goto(`${srv.base}/fixtures/greenhouse.html`);
  await page.fill("#phone", "user typed this");
  const panel = await panelFor(page);
  await panel.fill("#backend", srv.base);
  await panel.fill("#token", TOKEN);
  await panel.click("#save");
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
  await panel.click("#fill-all");
  await panel.waitForFunction(() => document.getElementById("status").textContent.includes("Questions:"));
  const status = await panel.textContent("#status");
  assert.equal(await panel.inputValue("#cv"), "gamma-ai--ml-engineer/20261207-120000");

  assert.equal(await page.inputValue("#first_name"), "Alex");
  assert.equal(await page.inputValue("#email"), "alex@example.com");
  assert.equal(await page.inputValue("#phone"), "user typed this");
  assert.match(status, /Phone \(user_value\)/);
  const file = await page.$eval("#resume", (input) => ({ name: input.files[0]?.name, size: input.files[0]?.size }));
  assert.deepEqual(file, { name: "Alex_Example_CV.pdf", size: PDF.length });
  assert.equal(await page.evaluate(() => window.__submitted ?? false), false);

  const upload = srv.audit.find((event) => event.action === "upload");
  assert.equal(upload.outcome, "filled");
  assert.equal(upload.sha256, createHash("sha256").update(PDF).digest("hex"));
  assert.equal(upload.document, "gamma-ai--ml-engineer/20261207-120000");
  assert.ok(srv.audit.some((event) => event.key === "phone" && event.reason === "user_value"));
  assert.ok(!JSON.stringify(srv.audit).includes("alex@example.com"), "audit must not copy values");

  const highlighted = await page.$eval("#gender", (el) => el.style.outline);
  assert.match(highlighted, /solid/);
  const backendPaths = new Set(srv.requests.filter((p) => !p.startsWith("/fixtures/") && !["/frame", "/favicon.ico"].includes(p)));
  assert.deepEqual([...backendPaths].filter((p) => !p.startsWith("/browser/")), []);   // no model endpoint, ever
  await panel.close();
  await page.close();
});

test("page scripts cannot reach the content script or read the token", async () => {
  const page = await context.newPage();
  await page.goto(`${srv.base}/fixtures/lever.html`);
  const panel = await panelFor(page);
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
  await panel.click("#fill-all");
  await panel.waitForFunction(() => !document.getElementById("fill-all").disabled);
  const seen = await page.evaluate(() => ({ api: typeof window.__ayaForm, html: document.documentElement.outerHTML.includes("test-token") }));
  assert.deepEqual(seen, { api: "undefined", html: false });
  await panel.close();
  await page.close();
});

test("TikTok-style form: Fill form adds and fills sections; a ticked replacement is applied and audited", async () => {
  const page = await context.newPage();
  await page.goto(`${srv.base}/resume/1234567890123456789/apply`);
  const panel = await panelFor(page);
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
  await panel.click("#fill-all");
  await panel.waitForFunction(() => document.getElementById("status").textContent.includes("Questions:"), null, { timeout: 60000 });
  // Not left busy. The status is only final here: a later pass of the same run rewrites it.
  await panel.waitForFunction(() => !document.getElementById("apply-sections").disabled, null, { timeout: 60000 });
  // Education has no "Present" and the profile has no expected graduation: the panel says what to do.
  assert.match(await panel.textContent("#status"), /Chung Ang University \(this form has no 'Present': pick the expected graduation date\)/);
  const work = await page.$$eval('[data-kind="career"] .resumeEditForm-item input', (inputs) => inputs.map((i) => i.value));
  assert.deepEqual(work.slice(0, 2), ["Acme Lab", "Team Leader"]);
  const cau = await page.$$eval('[data-kind="education"] .resumeEditForm-item', (items) => items.map((i) => i.querySelector(".atsx-select-selection-selected-value").textContent));
  assert.deepEqual(cau, ["Khoa Hanoi University", "Chung-Ang University"]);

  // Tick "replace with my profile" on the parsed HUST entry, then apply.
  const row = panel.locator("#sections .field", { hasText: "Hanoi University of Science and Technology" });
  await row.locator("input[type=checkbox]").check();
  await panel.evaluate(() => { document.getElementById("status").textContent = ""; });
  await panel.click("#apply-sections");
  // Two items run: the ticked HUST replacement, and the CAU dates again (still waiting for the user's date).
  await panel.waitForFunction(() => /Sections: 1 of 2 done/.test(document.getElementById("status").textContent), null, { timeout: 60000 });
  const schools = await page.$$eval('[data-kind="education"] .resumeEditForm-item', (items) => items.map((i) => i.querySelector(".atsx-select-selection-selected-value").textContent));
  assert.ok(schools.includes("Hanoi University of Science and Technology"), schools.join("|") + " :: " + await panel.textContent("#status"));
  assert.ok(srv.audit.some((event) => event.action === "update_entry" && event.outcome === "done"), JSON.stringify(srv.audit.filter((e) => e.action.endsWith("entry"))));
  assert.ok(srv.audit.some((event) => event.action === "add_entry" && event.label === "Acme Lab"));
  assert.ok(!srv.audit.some((event) => event.action === "remove_entry"), "extras are never removed unticked");
  await panel.close();
  await page.close();
});

test("screening pass orders sections before questions, applies facts/guesses, and saves verified overrides", async () => {
  const page = await context.newPage();
  await page.goto(`${srv.base}/resume/1234567890123456789/apply`);
  const panel = await panelFor(page);
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
  const start = srv.requests.length;
  await panel.click("#fill-all");
  await panel.waitForFunction(() => /Questions:/.test(document.getElementById("status").textContent), null, { timeout: 60000 });
  await panel.waitForFunction(() => !document.getElementById("fill-all").disabled);
  assert.match(await panel.textContent("#questions"), /Aya’s guess — check/);
  assert.match(await panel.textContent("#questions"), /Applied and verified/);
  assert.equal(await page.textContent("#ud-authorization .ud__select-selection-item"), "Yes");
  assert.equal(await page.textContent("#ud-sponsorship .ud__select-selection-item"), "No");
  assert.deepEqual((await page.locator("#ud-interests .ud__select-selection-item").allTextContents()).sort(), ["Engineering", "Research"]);
  assert.equal(await page.textContent("#ud-survey .ud__select-selection-item"), "Agree");
  const survey = panel.locator("#questions .question", { hasText: "The job post gave me enough information" });
  assert.match(await survey.textContent(), /Aya’s guess — check/);
  assert.match(await survey.textContent(), /Applied and verified/);
  assert.ok(srv.requests.includes("/api/v1/job/posts/1234567890123456789"), "job endpoint comes from the application URL");
  const paths = srv.requests.slice(start);
  assert.ok(paths.indexOf("/browser/profile-entries") < paths.indexOf("/browser/answers"));
  assert.ok(srv.audit.filter((e) => e.action === "answer").every((e) => Object.keys(e).every((k) => ["action", "ref", "outcome", "reason", "draft", "confidence"].includes(k))));
  const referral = panel.locator("#questions .question", { hasText: "Where did you hear" });
  await referral.getByRole("button", { name: "Recruitment Website", exact: true }).click();
  await referral.getByText("Apply and save", { exact: true }).click();
  await panel.waitForFunction(() => /Saved for this context/.test(document.getElementById("status").textContent));
  assert.equal(await page.textContent("#ud-referral .ud__select-selection-item"), "Recruitment Website");
  assert.ok(srv.requests.includes("/browser/answers/save"));
  await panel.click("#fill-all");
  await panel.waitForFunction(() => !document.getElementById("fill-all").disabled, null, { timeout: 60000 });
  assert.match(await referral.textContent(), /saved/);
  await page.evaluate(() => {
    history.pushState({}, "", "/resume/9876543210987654321/apply");
  });
  await panel.click("#fill-all");
  await panel.waitForFunction(() => !document.getElementById("fill-all").disabled, null, { timeout: 60000 });
  assert.match(await referral.textContent(), /your value/, "another job: the saved answer is not reused");
  assert.doesNotMatch(await referral.textContent(), /saved/);
  assert.equal(await page.textContent("#ud-referral .ud__select-selection-item"), "Recruitment Website", "user confirmation does not authorize later overwrite");
  assert.equal(await page.evaluate(() => window.__submitCount), 0);
  await panel.close(); await page.close();
});

test("cancellation and navigation discard a delayed answers response", async () => {
  for (const navigate of [false, true]) {
    const page = await context.newPage();
    await page.goto(`${srv.base}/resume/1234567890123456789/apply`);
    const panel = await panelFor(page);
    await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
    let release;
    const held = new Promise((resolve) => { release = resolve; });
    await panel.route("**/browser/answers", async (route) => {
      const data = route.request().postDataJSON();
      await held;
      await route.fulfill({ json: { answers: data.questions.map((q) => ({ ref: q.ref, answer: ["Yes"], kind: "guess", reason: "fixture" })) } });
    });
    const arrived = panel.waitForRequest("**/browser/answers");
    await panel.click("#fill-all"); await arrived;
    const auditStart = srv.audit.length;
    if (navigate) await page.goto(`${srv.base}/resume/1234567890123456789/apply?job=other`);
    else {
      assert.equal(await panel.locator("#cancel").isVisible(), true, "Cancel stays visible while answers are pending");
      await panel.click("#cancel");
    }
    release();
    await panel.waitForFunction(() => !document.getElementById("fill-all").disabled, null, { timeout: 60000 });
    assert.equal(await page.locator("#ud-authorization .ud__select-selection-item").count(), 0);
    assert.equal(await panel.locator("#questions .question").count(), 0);
    assert.ok(!srv.audit.slice(auditStart).some((event) => event.action === "answer"));
    assert.equal(await page.evaluate(() => window.__submitCount), 0);
    await panel.close(); await page.close();
  }
});


test("fresh micro1 Fill applies facts/saved/guesses; Q3 inline readback precedes save after dropdown selection", async () => {
  const page = await context.newPage();
  await page.goto(`${srv.base}/fixtures/micro1.html`);
  await page.addScriptTag({ path: join(ROOT, ".test-bundle/react-select.js") });
  await page.evaluate(() => window.mountReactSelect());
  const panel = await panelFor(page);
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
  let answerContext, saved = false;
  await panel.route("**/browser/answers", async (route) => {
    const data = route.request().postDataJSON();
    answerContext = { url: data.url, job: data.job };
    assert.equal(data.questions.length, 8);
    assert.equal(data.questions[0].kind, "text"); assert.equal(data.questions[0].input, "number");
    await route.fulfill({ json: { answers: data.questions.map((q, index) => ({ ref: q.ref,
      answer: index === 1 ? ["yes"] : index === 4 ? ["Yes"] : index === 3 ? ["Plus"] : [],
      kind: index === 1 ? "fact" : index === 3 ? "guess" : index === 4 ? "saved" : "none", reason: "fixture" })) } });
  });
  await panel.route("**/browser/answers/save", async (route) => {
    const data = route.request().postDataJSON();
    assert.deepEqual({ url: data.url, job: data.job }, answerContext);
    assert.equal(data.remember, "question");
    const index = await page.locator('input[type="radio"][id$="_yes"]').nth(1).isChecked();
    assert.equal(index, true, "committed page readback must already be true before saving");
    saved = true; await route.continue();
  });
  assert.equal(await panel.locator("#scan").count(), 0);
  await panel.getByRole("button", { name: "Fill", exact: true }).first().click();
  await panel.waitForFunction(() => !document.getElementById("fill-all").disabled);
  assert.equal(await page.locator('input[type="radio"][id$="_yes"]').first().isChecked(), true, "mocked availability fact applied");
  assert.equal(await page.locator('.react-select__single-value').first().textContent(), "Plus");
  assert.equal(await page.locator('.react-select__single-value').nth(1).textContent(), "Yes", "saved answer applied on the real Q5 options");
  assert.match(await panel.locator('[data-group="Check these"]').textContent(), /Aya’s guess/);
  assert.match(await panel.locator('[data-group="Needs you"]').textContent(), /active personal ChatGPT account/);
  const row = panel.locator(".question", { hasText: "Do you have an active personal ChatGPT account" });
  await row.getByRole("button", { name: "yes", exact: true }).click();
  await panel.waitForFunction(() => /Saved for this context/.test(document.getElementById("status").textContent));
  assert.equal(saved, true);
  await panel.close(); await page.close();
});

test("one Fill applies saved State then discovers and applies the newly revealed City question", async () => {
  const page = await context.newPage();
  const panelRequests = [];
  try {
    await page.goto(`${srv.base}/fixtures/dependent-location.html`);
    const panel = await panelFor(page);
    try {
      await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
      await panel.route("**/browser/answers", async (route) => {
        const { questions } = route.request().postDataJSON();
        panelRequests.push(questions.map((q) => q.question));
        await route.fulfill({ json: { answers: questions.map((q) => ({ ref: q.ref,
          kind: "saved", answer: q.question === "State" ? ["North Province"] : ["River City"] })) } });
      });
      await panel.click("#fill-all");
      await panel.waitForFunction(() => !document.getElementById("fill-all").disabled);
      assert.equal(await page.inputValue("#state"), "North Province");
      assert.equal(await page.inputValue("#city"), "River City");
      assert.deepEqual(panelRequests, [["State"], ["Which city would you work in?"]]);
      assert.match(await panel.textContent("#status"), /Questions: Filled 2 of 2 questions/);
      assert.equal(await panel.locator('[data-group="Filled"] .question').count(), 2);
      assert.equal(await page.evaluate(() => window.__submitCount), 0);
    } finally { await panel.close(); }
  } finally { await page.close(); }
});

test("details Fill counts an equal LinkedIn as already set, preserves ownership, and uploads through Resume", async () => {
  const page = await context.newPage();
  try {
    await page.goto(`${srv.base}/fixtures/micro1-details.html`);
    const url = "https://www.linkedin.com/in/alex-example/";
    const input = page.getByPlaceholder("Enter your LinkedIn URL");
    await input.fill(url);
    await page.evaluate(() => {
      window.__writes = 0; window.__submitCount = 0;
      document.querySelector('input[placeholder*="LinkedIn"]').addEventListener("input", () => window.__writes++);
      document.querySelector("form").addEventListener("submit", (event) => { event.preventDefault(); window.__submitCount++; });
    });
    const panel = await panelFor(page);
    try {
      await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
      const auditStart = srv.audit.length;
      await panel.click("#fill-all");
      await panel.waitForFunction(() => !document.getElementById("fill-all").disabled);
      const status = await panel.textContent("#status");
      assert.match(status, /Filled 2 of 2 fields/);
      assert.match(status, /Already set: LinkedIn/);
      assert.doesNotMatch(status, /LinkedIn \(user_value\)/);
      const event = srv.audit.slice(auditStart).find((e) => e.key === "linkedin");
      assert.equal(event.outcome, "filled"); assert.equal(event.reason, "already_set");
      assert.equal(await input.inputValue(), url);
      assert.equal(await page.evaluate(() => window.__writes), 0, "equal value must not dispatch write events");
      assert.equal(await page.$eval("#file", (input) => input.files[0]?.name), "Alex_Example_CV.pdf");
      assert.equal(await panel.locator('[data-group="Needs you"] .field > .label', { hasText: /^file$/i }).count(), 0);
      assert.equal(await page.evaluate(() => window.__submitCount), 0);

      // Matching is an observation, never permission to replace that user's value on a later Fill.
      await panel.route("**/browser/profile-values?*", (route) => route.fulfill({ json: { values: { linkedin: "https://linkedin.example/another" } } }));
      await panel.click("#fill-all");
      await panel.waitForFunction(() => !document.getElementById("fill-all").disabled);
      assert.match(await panel.textContent("#status"), /LinkedIn \(user_value\)/);
      assert.equal(await input.inputValue(), url);
      assert.equal(await page.evaluate(() => window.__writes), 0);
    } finally { await panel.close(); }
  } finally { await page.close(); }
});

async function leverPanel() {
  const page = await context.newPage();
  await page.goto(`${srv.base}/fixtures/lever.html`);
  await page.evaluate(() => {
    window.__submitCount = 0;
    document.querySelector("form").addEventListener("submit", (event) => { event.preventDefault(); window.__submitCount++; });
  });
  const panel = await panelFor(page);
  await panel.waitForFunction(() => document.getElementById("status").textContent.startsWith("Connected"));
  return { page, panel };
}
const fill = async (panel) => {
  await panel.click("#fill-all");
  await panel.waitForFunction(() => !document.getElementById("fill-all").disabled, null, { timeout: 60000 });
};

test("Lever draft end to end: strict reasoning contract, draft applied and labelled, Looks good saves for this job, never submits", async () => {
  const { page, panel } = await leverPanel();
  srv.contract = "reasoning";
  const start = srv.bodies.length;
  try {
    await fill(panel);
    const sent = srv.bodies.slice(start).filter((b) => b.path === "/browser/answers");
    assert.equal(sent.length, 1);
    assert.deepEqual(sent[0].data.features, ["reasoning"]);
    const textarea = sent[0].data.questions.find((q) => q.input === "textarea");
    assert.equal(textarea.placeholder, "Add a cover letter or anything else you want to share.");
    const twitter = sent[0].data.questions.find((q) => q.question === "Twitter URL");
    assert.deepEqual(Object.keys(twitter).sort(), ["input", "kind", "multi", "options", "question", "ref", "section"], "plain questions carry no new keys");
    const draft = await page.inputValue("textarea[name=comments]");
    assert.match(draft, /^I would welcome the chance/);
    const check = panel.locator('[data-group="Check these"]');
    assert.match(await check.textContent(), /Draft — check before submitting/);
    assert.match(await check.textContent(), /From your research summary\./);
    assert.match(await panel.textContent("#status"), /1 draft to check/);
    await page.fill("textarea[name=comments]", `${draft} Edited by me.`);
    await check.getByRole("button", { name: "Looks good — save for this job" }).click();
    await panel.waitForFunction(() => /Draft saved for this job/.test(document.getElementById("status").textContent));
    const save = srv.bodies.slice(start).find((b) => b.path === "/browser/answers/save");
    assert.equal(save.data.remember, "application");
    assert.deepEqual(save.data.answer, [`${draft} Edited by me.`]);
    assert.equal(save.data.question.input, "textarea");
    assert.ok(srv.audit.filter((e) => e.action === "answer").every((e) => !JSON.stringify(e).includes("welcome")), "audit never copies the draft");
    assert.equal(await page.evaluate(() => window.__submitCount), 0);
  } finally { srv.contract = null; await panel.close(); await page.close(); }
});

test("an older backend's 422 is retried once in the old shape; other failures are not retried", async () => {
  const { page, panel } = await leverPanel();
  srv.contract = "legacy";
  let start = srv.bodies.length;
  try {
    await fill(panel);
    const sent = srv.bodies.slice(start).filter((b) => b.path === "/browser/answers");
    assert.equal(sent.length, 2, "one rejected request, one retry");
    assert.deepEqual(sent[0].data.features, ["reasoning"]);
    const retry = sent[1].data;
    assert.equal(retry.features, undefined); assert.equal(retry.answered, undefined); assert.equal("description" in retry.job, false);
    assert.ok(retry.questions.every((q) => Object.keys(q).every((key) => ["ref", "question", "section", "kind", "input", "options", "multi"].includes(key))));
    assert.equal(retry.questions.find((q) => q.question === "Additional information").input, "text");
    assert.match(await panel.textContent("#status"), /Questions:/);

    // A question-scope save is valid on an older backend as is (bridge.test covers the application-scope retry).
    const row = panel.locator(".question", { hasText: "Twitter URL" });
    await row.getByLabel("Your answer").fill("@example");
    await row.getByRole("button", { name: "Apply and save" }).click();
    await panel.waitForFunction(() => /Saved/.test(document.getElementById("status").textContent));
    const saves = srv.bodies.slice(start).filter((b) => b.path === "/browser/answers/save");
    assert.equal(saves.at(-1).data.remember, "question");

    srv.contract = null; srv.fail = { status: 500, detail: [{ loc: ["body"], msg: "backend exploded" }] };
    start = srv.bodies.length;
    await fill(panel);
    assert.equal(srv.bodies.slice(start).filter((b) => b.path === "/browser/answers").length, 1, "no retry on a 500");
    assert.match(await panel.textContent("#status"), /body: backend exploded/);
    assert.equal(await page.evaluate(() => window.__submitCount), 0);
  } finally { srv.contract = null; srv.fail = null; await panel.close(); await page.close(); }
});
