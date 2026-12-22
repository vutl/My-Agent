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
  await page?.close();
  page = await browser.newPage();
  await blockExternal(page, srv.base);
  await page.goto(`${srv.base}/resume/1234567890123456789/apply`);
  await page.addScriptTag({ path: join(ROOT, "dist/content.js") });
});
const call = (m) => page.evaluate((message) => window.__ayaForm.handle(message), m);
async function find(text) {
  const scan = await call({ type: "scan-questions" });
  const q = scan.find((q) => q.question.includes(text));
  assert.ok(q, JSON.stringify(scan));
  return call({ type: "read-options", ref: q.ref });
}
const popups = () => page.locator(".ud__select__dropdown, .atsx-select-dropdown, [role=listbox]").count();

test("ud discovery excludes repeatable sections; reading options selects nothing and closes all menus", async () => {
  const fields = await call({ type: "scan" });
  assert.equal(fields.fields.find((field) => field.id === "name").key, "full_name", "nested Basic Information labels belong to S2");
  const questions = await call({ type: "scan-questions" });
  assert.equal(questions.length, 10);
  assert.equal(await page.locator(".ud__select input.ud__select__selector__search__input[role=combobox][readonly]").count(), 8);
  assert.equal(questions.filter((q) => q.multi).length, 2, "multiSelect class establishes cardinality");
  const survey = questions.find((q) => q.question.startsWith("The job post gave me"));
  assert.equal(survey.question, "The job post gave me enough information to understand what the team does and assess whether the role would be a good fit for me.");
  assert.equal(questions.find((q) => q.question.includes("gender identity")).question, "What term best describes your gender identity?");
  assert.equal(questions.find((q) => q.question.includes("gender identity")).section, "Demographic Survey");
  assert.equal(questions.find((q) => q.question.includes("right to work")).section, "Work Authorization");
  assert.equal(survey.section, "Others");
  assert.ok(questions.every((q) => !/Language|School|Proficiency/.test(q.question)));
  for (const q of questions) {
    const read = await call({ type: "read-options", ref: q.ref });
    assert.ok(read, `options must open for ${q.question}`);
    assert.ok(read.options.length >= 2);
    assert.deepEqual(read.current, []);
    assert.equal(await popups(), 0);
  }
  assert.equal(await page.evaluate(() => window.__submitCount), 0);
});

test("live referral wording and options allow multiple choices in the persistent dropdown", async () => {
  const q = await find("Where did you hear about this opportunity?");
  assert.equal(q.multi, true);
  assert.deepEqual(q.options, ["Campus Event (e.g. Career Fair, Recruitment Talk, etc.)", "School career development office",
    "Word-of-mouth through friends/campus ambassadors", "Recruitment Website", "Recommendation by company employee",
    "Social Networking Platforms", "Internet Search", "Others"]);
  const context = await call({ type: "job-context" });
  const answer = ["Recruitment Website", "Internet Search"];
  assert.deepEqual(await call({ type: "choose", question: q, answer, context }), { ok: true, reason: "verified" });
  assert.deepEqual((await find("Where did you hear")).current.sort(), answer.sort());
  assert.equal(await popups(), 0);
});

test("exact single and persistent multi choices read back the complete set; user changes survive", async () => {
  const context = await call({ type: "job-context" });
  const q = await find("right to work");
  assert.deepEqual(await call({ type: "choose", question: q, answer: ["Yes"], context }), { ok: true, reason: "verified" });
  assert.equal(await popups(), 0);
  let multi = await find("areas interest");
  assert.equal(multi.multi, true);
  assert.deepEqual(await call({ type: "choose", question: multi, answer: ["Engineering", "Research"], context }), { ok: true, reason: "verified" });
  assert.equal(await popups(), 0);
  multi = await find("areas interest");
  assert.deepEqual(multi.current.sort(), ["Engineering", "Research"]);
  assert.equal((await call({ type: "choose", question: multi, answer: ["Design"], context })).ok, true);
  await page.click("#ud-interests .ud__select__selector");
  await page.getByText("Research", { exact: true }).last().click();
  await page.keyboard.press("Escape");
  const edited = await find("areas interest");
  assert.equal((await call({ type: "choose", question: edited, answer: ["Engineering"], context })).reason, "user_value");
  assert.equal((await call({ type: "choose", question: edited, answer: ["Engineering"], context, confirmed: true })).reason, "user_value");
  assert.equal(await page.evaluate(() => window.__submitCount), 0);
});

test("native select/radio, ARIA, atsx and ant discovery retains complete question labels", async () => {
  const long = "Please describe which career area you prefer for this application and why it interests you. ".repeat(4);
  await page.evaluate((long) => {
    const div = document.createElement("div");
    div.innerHTML = `<label for="native-q">${long}</label><select id="native-q"><option value="">Choose</option><option>Alpha</option><option>Beta</option></select>
      <fieldset><legend>Have you been referred for this role?</legend><label><input type="radio" name="referral-q" value="y">Yes</label><label><input type="radio" name="referral-q" value="n">No</label></fieldset>
      <div class="atsx-form-item"><label>Which work area interests you?</label><div role="combobox" tabindex="0" style="height:25px;border:1px solid">Choose</div></div>
      <div class="ant-form-item"><label>Which office do you prefer?</label><div class="ant-select" style="height:25px;border:1px solid"><div class="ant-select-selector"><input role="combobox"></div></div></div>`;
    document.body.append(div);
  }, long);
  const scan = await call({ type: "scan-questions" });
  const native = scan.find((q) => q.question === long.trim());
  assert.ok(native && native.question.length > 200);
  assert.deepEqual(native.options, ["Alpha", "Beta"]);
  const radio = scan.find((q) => q.question.includes("been referred"));
  assert.deepEqual(radio.options, ["Yes", "No"]);
  assert.equal(scan.filter((q) => q.question.includes("office do you prefer")).length, 1);
  assert.equal(scan.filter((q) => q.question.includes("work area interests")).length, 1);
  const context = await call({ type: "job-context" });
  assert.equal((await call({ type: "choose", question: native, answer: ["Beta"], context })).ok, true);
  assert.equal((await call({ type: "choose", question: radio, answer: ["Yes"], context })).ok, true);
  assert.equal(await page.isChecked("input[name=referral-q][value=y]"), true);
});

test("unavailable options, replaced DOM, changed labels/context and stale user snapshots cannot mutate", async () => {
  const context = await call({ type: "job-context" });
  let q = await find("right to work");
  assert.equal((await call({ type: "choose", question: q, answer: ["YES"], context })).ok, false);
  await page.evaluate(() => { document.getElementById("question-authorization").textContent = "Changed question"; });
  assert.equal((await call({ type: "choose", question: q, answer: ["Yes"], context })).reason, "stale");
  q = await find("Changed question");
  await page.evaluate(() => { const el = document.getElementById("ud-authorization"); el.replaceWith(el.cloneNode(true)); });
  assert.equal((await call({ type: "choose", question: q, answer: ["Yes"], context })).reason, "stale");
  q = await find("sponsorship");
  await page.click("#ud-sponsorship .ud__select__selector");
  await page.locator(".ud__select__list__item").filter({ hasText: /^Yes$/ }).click();
  assert.equal((await call({ type: "choose", question: q, answer: ["No"], context, confirmed: true })).reason, "stale");
  const fresh = await find("sponsorship");
  assert.equal((await call({ type: "choose", question: fresh, answer: ["No"], context: { ...context, url: context.url + "#changed" }, confirmed: true })).reason, "stale");
});

test("cancel during popup wait closes menus and prevents a delayed choice", async () => {
  const context = await call({ type: "job-context" });
  const q = await find("right to work");
  await page.evaluate(() => {
    document.addEventListener("click", (e) => {
      if (!e.target.closest("#ud-authorization .ud__select__selector")) return;
      setTimeout(() => window.__ayaForm.handle({ type: "cancel" }), 0);
      document.querySelectorAll(".ud__select__list__item").forEach((o) => o.remove());
    });
  });
  const result = await call({ type: "choose", question: q, answer: ["Yes"], context });
  assert.equal(result.ok, false);
  assert.equal(await popups(), 0);
  assert.equal(await page.locator("#ud-authorization .ud__select-selection-item").count(), 0);
});

test("job context same-origin fetch uses credentials, removes contacts and control values", async () => {
  await page.route("**/fixture-job", (route) => route.fulfill({ json: { data: { id: "job-a", title: "Engineer", company: "Example", city: "Seoul", country: "South Korea" } } }));
  await page.evaluate(() => {
    const note = document.createElement("p"); note.textContent = "Contact alex@example.com or +82 10 1234 5678"; document.body.append(note);
    document.querySelector("#name").value = "Private Applicant";
  });
  const result = await call({ type: "job-context", endpoint: "/fixture-job" });
  assert.equal(result.job.posting_id, "job-a");
  assert.ok(!JSON.stringify(result).includes("alex@example.com") && !JSON.stringify(result).includes("Private Applicant"));
  await assert.rejects(call({ type: "job-context", endpoint: "https://other.example/job" }), /same origin/);
});

test("resume application URL derives job endpoint and parses the live job_post_detail contract", async () => {
  const requests = [];
  await page.route("**/api/v1/job/posts/*", async (route) => {
    requests.push(new URL(route.request().url()));
    assert.equal((await route.request().allHeaders())["cookie"], "job-session=invented");
    await route.fulfill({ json: { data: { job_post_detail: { title: "Research Engineer", city_info: { en_name: "Ho Chi Minh City" } } } } });
  });
  await page.context().addCookies([{ name: "job-session", value: "invented", url: srv.base }]);
  assert.equal(await page.locator('[data-job-endpoint], script[type="application/ld+json"]').count(), 0);
  const result = await call({ type: "job-context" });
  assert.equal(result.job.posting_id, "1234567890123456789", "job IDs are not phone numbers");
  assert.equal(result.job.title, "Research Engineer");
  assert.equal(result.job.city, "Ho Chi Minh City");
  assert.equal(result.job.country, "");
  assert.equal(requests.length, 1);
  assert.equal(requests[0].pathname, "/api/v1/job/posts/1234567890123456789");
  assert.equal(requests[0].origin, srv.base);
  assert.equal(requests[0].searchParams.get("portal_type"), "6");
  assert.equal(requests[0].searchParams.get("with_recommend"), "false");
});

test("endpoint failure falls back to title and stable text without widget choices or contact values", async () => {
  await page.route("**/api/v1/job/posts/*", (route) => route.fulfill({ status: 503, body: "offline" }));
  const before = await call({ type: "job-context" });
  assert.equal(before.job.title, "Apply");
  assert.equal(before.job.posting_id, "1234567890123456789");
  assert.ok(before.job.text);
  const q = await find("right to work");
  assert.equal((await call({ type: "choose", question: q, answer: ["Yes"], context: before })).ok, true);
  assert.deepEqual(await call({ type: "job-context" }), before);
});

test("a widget trigger implemented as a default submit button cannot submit the application", async () => {
  await page.evaluate(() => {
    const field = document.createElement("div"); field.className = "ud-formily-item";
    field.innerHTML = '<label id="button-label">Which shift do you prefer?</label><button role="combobox" aria-labelledby="button-label">Choose shift</button>';
    document.getElementById("form").append(field);
  });
  const scan = await call({ type: "scan-questions" });
  const question = scan.find((q) => q.question === "Which shift do you prefer?");
  assert.ok(question);
  await call({ type: "read-options", ref: question.ref });
  assert.equal(await page.evaluate(() => window.__submitCount), 0);
});

test("a textarea question carries its placeholder, limits, helper, counter, required mark and heading", async () => {
  await page.evaluate(() => {
    const box = document.createElement("section");
    box.innerHTML = `<h3>Motivation</h3>
      <div class="field"><label for="why-role">Why do you want to join? <span class="required">*</span></label>
        <p id="why-hint">Max 300 words</p>
        <textarea id="why-role" aria-describedby="why-hint" placeholder="Tell us briefly" maxlength="300" style="width:300px;height:80px"></textarea>
        <span class="counter">0/300</span></div>
      <div class="field"><label for="huge">Favourite quote</label><input id="huge" type="text" maxlength="524288" minlength="900"></div>
      <div class="field"><label for="hours">Hours per week</label><input id="hours" type="number" min="1" max="60" step="0.5"></div>`;
    document.body.append(box);
  });
  const scan = await call({ type: "scan-questions" });
  const q = scan.find((item) => item.question.startsWith("Why do you want to join?"));
  assert.ok(q, JSON.stringify(scan));
  assert.equal(q.kind, "text"); assert.equal(q.input, "textarea");
  assert.equal(q.placeholder, "Tell us briefly");
  assert.equal(q.maxLength, 300);
  assert.equal(q.helper, "Max 300 words\n0/300", "one hint per line, the counter alone on its line");
  assert.equal(q.required, true);
  assert.equal(q.section, "Motivation");
  const huge = scan.find((item) => item.question === "Favourite quote");
  assert.equal(huge.maxLength, 500, "form limits are clamped to the answer cap");
  assert.equal(huge.minLength, undefined, "a minimum above the maximum is dropped");
  assert.equal(huge.required, undefined);
  const hours = scan.find((item) => item.question === "Hours per week");
  assert.deepEqual([hours.input, hours.min, hours.max, hours.step], ["number", 1, 60, 0.5]);
});

test("choice questions carry no placeholder and a react-select placeholder is not a hint", async () => {
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = `<div class="ant-form-item"><label>Which office do you prefer?</label><div class="ant-select" style="height:25px;border:1px solid"><div class="ant-select-selector"><input role="combobox" placeholder="Pick one"></div></div></div>
      <div class="team-field"><label id="team-label">Preferred team</label>
        <div class="team__control" style="height:25px;border:1px solid"><div id="team-placeholder" class="team__placeholder">Select...</div>
        <input role="combobox" aria-labelledby="team-label" aria-describedby="team-placeholder"></div></div>`;
    document.body.append(div);
  });
  const scan = await call({ type: "scan-questions" });
  const office = scan.find((q) => q.question === "Which office do you prefer?");
  assert.ok(office && !("placeholder" in office) && !("maxLength" in office));
  const team = scan.find((q) => q.question === "Preferred team");
  assert.ok(team, JSON.stringify(scan));
  assert.equal(team.helper, undefined);
});

test("long text answers respect the textarea cap, field limits, CRLF readback and the user's own edits", async () => {
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = `<div><label for="essay">Describe a project you led</label><textarea id="essay" style="width:300px;height:80px"></textarea></div>
      <div><label for="short-essay">Summarize your thesis</label><textarea id="short-essay" maxlength="300" style="width:300px;height:80px"></textarea></div>
      <div><label for="one-line">Your headline</label><input id="one-line" type="text"></div>
      <div><label for="lines">List your tools</label><textarea id="lines" style="width:300px;height:80px"></textarea></div>`;
    document.body.append(div);
  });
  const context = await call({ type: "job-context" });
  const essay = await find("Describe a project you led");
  assert.deepEqual(await call({ type: "choose", question: essay, answer: ["a".repeat(1200)], context }), { ok: true, reason: "verified" });
  assert.equal((await page.inputValue("#essay")).length, 1200);
  const short = await find("Summarize your thesis");
  assert.equal((await call({ type: "choose", question: short, answer: ["b".repeat(301)], context })).reason, "invalid_value");
  assert.equal(await page.inputValue("#short-essay"), "");
  const line = await find("Your headline");
  assert.equal((await call({ type: "choose", question: line, answer: ["c".repeat(600)], context })).reason, "invalid_value");
  assert.equal(await page.inputValue("#one-line"), "");
  const lines = await find("List your tools");
  assert.deepEqual(await call({ type: "choose", question: lines, answer: ["Python\r\nSQL"], context }), { ok: true, reason: "verified" });
  assert.equal(await page.inputValue("#lines"), "Python\nSQL");
  await page.fill("#essay", "My own words");
  const edited = await find("Describe a project you led");
  assert.equal((await call({ type: "choose", question: edited, answer: ["d".repeat(800)], context })).reason, "user_value");
  assert.equal(await page.inputValue("#essay"), "My own words");
  assert.equal(await page.evaluate(() => window.__submitCount), 0);
});

test("job description is plain text from the posting, without markup, contacts or loading its images", async () => {
  const images = [];
  page.on("request", (request) => { if (request.url().includes("tracker.png")) images.push(request.url()); });
  await page.route("**/api/v1/job/posts/*", (route) => route.fulfill({ json: { data: { job_post_detail: { title: "Research Engineer",
    description: "<p>Build retrieval systems.</p><img src='/tracker.png'><ul><li>Python</li><li>Write to jobs@example.com</li></ul>",
    requirement: "<p>Evaluation from 2020-01 - 2024-03 work.</p><p>Call +1 555 010 0199.</p>" } } } }));
  const result = await call({ type: "job-context" });
  assert.equal(result.job.description, "Build retrieval systems. Python Write to [email] Evaluation from 2020-01 - 2024-03 work. Call [phone].");
  assert.ok(result.job.text.length <= 2000);
  assert.deepEqual(images, []);
});

test("a live counter updated by the site after a draft is written does not stale the next question", async () => {
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = `<div class="field"><label for="why-live">Why are you interested in this role?</label>
        <textarea id="why-live" style="width:300px;height:80px"></textarea><div class="live-counter">0/3000</div></div>
      <div class="field"><label for="py-years">Years of Python experience</label><input id="py-years" type="number" min="0" max="50" step="1"></div>`;
    document.body.append(div);
    const area = document.getElementById("why-live");
    area.addEventListener("input", () => { area.parentElement.querySelector(".live-counter").textContent = `${area.value.length}/3000`; });
  });
  const context = await call({ type: "job-context" });
  assert.match(context.job.text, /0\/3000/);
  const why = await find("Why are you interested in this role?");
  const years = await find("Years of Python experience");
  assert.deepEqual(await call({ type: "choose", question: why, answer: ["I enjoy building evaluation tools."], context }), { ok: true, reason: "verified" });
  assert.match((await call({ type: "job-context" })).job.text, /34\/3000/, "the site's counter changed the page text");
  assert.deepEqual(await call({ type: "choose", question: years, answer: ["3"], context }), { ok: true, reason: "verified" });
  assert.equal(await page.inputValue("#py-years"), "3");
});

test("step=any is sent as a decimal step; a missing step stays whole-number only", async () => {
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = `<div><label for="gpa">GPA</label><input id="gpa" type="number" step="any"></div>
      <div><label for="count">Number of papers</label><input id="count" type="number"></div>`;
    document.body.append(div);
  });
  const scan = await call({ type: "scan-questions" });
  const gpa = scan.find((q) => q.question === "GPA"), count = scan.find((q) => q.question === "Number of papers");
  assert.ok(gpa.step > 0 && !Number.isInteger(gpa.step), `step ${gpa.step}`);
  assert.equal(count.step, undefined);
  const context = await call({ type: "job-context" });
  assert.deepEqual(await call({ type: "choose", question: gpa, answer: ["3.8"], context }), { ok: true, reason: "verified" });
});

test("a counter next to another hint stays on its own line, so it still reads as a limit without maxlength", async () => {
  await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = `<div class="field"><label for="pitch">Your pitch</label><p>Keep it relevant to the role</p>
      <textarea id="pitch" style="width:300px;height:80px"></textarea><span>0/1000</span></div>`;
    document.body.append(div);
  });
  const q = (await call({ type: "scan-questions" })).find((item) => item.question === "Your pitch");
  assert.equal(q.maxLength, undefined, "no maxlength attribute");
  assert.equal(q.helper, "Keep it relevant to the role\n0/1000");
  // The backend's rule (draft_guard.limits_for): a line split on \n | · that is only a counter is a limit.
  assert.ok(q.helper.split(/[\n|·]/).some((line) => /^\s*\d+\s*\/\s*\d+\s*$/.test(line)));
});
