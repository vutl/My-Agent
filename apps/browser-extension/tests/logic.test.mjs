// Perception, resolver and actions on fixture pages (content script injected directly, no extension).
import assert from "node:assert/strict";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { blockExternal, chromiumPath, ROOT, startServer, VALUES } from "./helpers.mjs";

const FIXTURES = ["greenhouse", "lever", "ashby", "vi_ko", "hostile"];
let browser, srv;

before(async () => {
  srv = await startServer();
  browser = await chromium.launch({ executablePath: chromiumPath(), headless: true });
});
after(async () => {
  await browser?.close();
  srv?.server.close();
});

async function open(name) {
  const page = await browser.newPage();
  await blockExternal(page, srv.base);
  const frame = `http://localhost:${srv.port}/frame`;
  await page.goto(`${srv.base}/fixtures/${name}.html?frame=${encodeURIComponent(frame)}`);
  await page.addScriptTag({ path: join(ROOT, "dist/content.js") });
  return page;
}

/** Scan and compare each field's key with the fixture's data-expect. */
async function scanned(page) {
  return page.evaluate(async () => {
    const scan = await window.__ayaForm.handle({ type: "scan" });
    const rows = scan.fields.map((field) => {
      const element = window.__ayaForm.registry.targets.get(field.ref)[0];
      return { ...field, expect: element.dataset.expect ?? null, elementId: element.id || element.name };
    });
    const missed = [...document.querySelectorAll("[data-expect]")]
      .filter((el) => el.dataset.expect && el.dataset.expect !== "hidden")
      .filter((el) => !rows.some((row) => window.__ayaForm.registry.targets.get(row.ref).includes(el)))
      .map((el) => el.id || el.name);
    return { scan, rows, missed };
  });
}

test("resolver precision on standard fields is at least 98% and hidden fields are never seen", async () => {
  let predicted = 0, correct = 0, expected = 0, found = 0;
  const wrong = [];
  for (const name of FIXTURES) {
    const page = await open(name);
    const { rows, missed } = await scanned(page);
    assert.deepEqual(missed, [], `${name}: visible fields not scanned`);
    assert.ok(!rows.some((row) => row.expect === "hidden"), `${name}: a hidden or password field was scanned`);
    for (const row of rows) {
      if (row.expect === null) continue;
      if (row.expect) expected++;
      if (row.key) {
        predicted++;
        if (row.key === row.expect) correct++;
        else wrong.push(`${name}:${row.elementId} label="${row.label}" got=${row.key} want=${row.expect || "none"} (${row.rule})`);
      }
      if (row.expect && row.key === row.expect) found++;
    }
    await page.close();
  }
  const precision = correct / predicted;
  console.log(`precision ${correct}/${predicted} = ${precision.toFixed(3)}; recall ${found}/${expected}`);
  assert.deepEqual(wrong, []);
  assert.ok(precision >= 0.98);
  assert.ok(found / expected >= 0.95, `recall ${found}/${expected}`);
});

async function fillAll(page) {
  return page.evaluate(async (values) => {
    const scan = await window.__ayaForm.handle({ type: "scan" });
    const actions = scan.fields.filter((f) => f.key && values[f.key]).map((f) => ({ ref: f.ref, key: f.key, value: values[f.key] }));
    return (await window.__ayaForm.handle({ type: "fill", actions })).results;
  }, VALUES);
}

test("filling never overwrites what the user typed and refills only Aya's own values", async () => {
  const page = await open("greenhouse");
  await page.fill("#email", "typed-by-user@example.com");
  const results = await fillAll(page);
  assert.equal(await page.inputValue("#email"), "typed-by-user@example.com");
  assert.equal(results.find((r) => r.key === "email").reason, "user_value");
  assert.equal(await page.inputValue("#first_name"), "Alex");
  assert.equal(await page.inputValue("#last_name"), "Example");
  assert.equal(await page.inputValue("#candidate-location"), "Seoul");
  assert.equal(await page.$eval("#school", (s) => s.options[s.selectedIndex].text), "Chung-Ang University");
  assert.equal(await page.$eval("#degree", (s) => s.options[s.selectedIndex].text), "Master's Degree");
  assert.equal(await page.inputValue("#preferred_name"), "");
  assert.equal(await page.inputValue("#q_sponsor"), "");

  await page.fill("#first_name", "Al");                      // the user corrects Aya's value
  const second = await fillAll(page);
  assert.equal(await page.inputValue("#first_name"), "Al");
  assert.equal(second.find((r) => r.key === "first_name").reason, "user_value");
  assert.equal(second.find((r) => r.key === "last_name").outcome, "filled");   // still Aya's: refilled
  const owners = await page.evaluate(async () => (await window.__ayaForm.handle({ type: "scan" })).fields
    .filter((f) => ["first_name", "last_name"].includes(f.key)).map((f) => f.owner));
  assert.deepEqual(owners, ["user", "aya"]);
  assert.equal(await page.evaluate(() => window.__submitted ?? false), false);
  await page.close();
});

test("controlled inputs keep the value (React-style state) and selects match country names", async () => {
  const page = await open("ashby");
  const results = await fillAll(page);
  assert.ok(results.every((r) => r.outcome === "filled"), JSON.stringify(results));
  await page.click("h2");                                     // blur: the page re-renders from its state
  const state = await page.evaluate(() => window.__state());
  assert.equal(state._systemfield_name, "Alex Example");
  assert.equal(state._systemfield_email, "alex@example.com");
  assert.equal(await page.inputValue("#_systemfield_name"), "Alex Example");
  assert.equal(await page.inputValue("#country_q"), "KR");
  assert.equal(state.pronouns_q, "");
  await page.close();
});

test("hostile page: honeypots, references, password and the cross-origin frame stay untouched", async () => {
  const page = await open("hostile");
  const { scan } = await scanned(page);
  assert.ok(scan.frames.some((frame) => frame.crossOrigin && frame.src.includes("localhost")));
  await fillAll(page);
  for (const id of ["hp1", "hp2", "hp3", "hp4", "pw", "r1", "r2", "r3", "e1", "inj", "mgr", "cw", "cc"]) {
    assert.equal(await page.inputValue(`#${id}`), "", id);
  }
  assert.equal(await page.inputValue("#fn"), "Alex");
  assert.equal(await page.inputValue("#e2"), "Chung-Ang University");
  const frameEmail = await page.frame({ url: /\/frame/ }).inputValue("#x");
  assert.equal(frameEmail, "");
  await page.close();
});

test("upload sets the PDF on a hidden file input and refuses a non-PDF input", async () => {
  const page = await open("greenhouse");
  const result = await page.evaluate(async () => {
    const scan = await window.__ayaForm.handle({ type: "scan" });
    const resume = scan.fields.find((f) => f.key === "resume");
    const data = btoa("%PDF-1.7 test");
    return (await window.__ayaForm.handle({ type: "upload", ref: resume.ref, data, filename: "Alex_CV.pdf", mime: "application/pdf" })).results[0];
  });
  assert.equal(result.outcome, "filled");
  assert.equal(await page.$eval("#resume", (input) => input.files[0].name), "Alex_CV.pdf");
  const again = await page.evaluate(async () => {
    const scan = await window.__ayaForm.handle({ type: "scan" });
    return scan.fields.find((f) => f.key === "resume").owner;
  });
  assert.equal(again, "aya");
  await page.evaluate(() => document.getElementById("cover_letter").setAttribute("accept", ".docx"));
  const refused = await page.evaluate(async () => {
    const scan = await window.__ayaForm.handle({ type: "scan" });
    const cover = scan.fields.find((f) => f.key === "cover_letter");
    return (await window.__ayaForm.handle({ type: "upload", ref: cover.ref, data: btoa("x"), filename: "a.pdf", mime: "application/pdf" })).results[0];
  });
  assert.equal(refused.reason, "pdf_not_accepted");
  await page.close();
});

test("diffs report fields that appear later and validation errors", async () => {
  const page = await open("greenhouse");
  await page.evaluate(() => window.__ayaForm.handle({ type: "scan" }));
  await page.evaluate(() => {
    const form = document.getElementById("application-form");
    const div = document.createElement("div");
    div.innerHTML = '<label for="late">GitHub</label><input id="late">';
    form.prepend(div);
    const email = document.getElementById("email");
    email.setAttribute("aria-invalid", "true");
    email.setAttribute("aria-describedby", "email-err");
    const err = document.createElement("span");
    err.id = "email-err";
    err.textContent = "Enter a valid email";
    email.after(err);
  });
  const scan = await page.evaluate(() => window.__ayaForm.handle({ type: "scan" }));
  assert.equal(scan.changes.added.length, 1);
  assert.equal(scan.fields.find((f) => f.ref === scan.changes.added[0]).key, "github");
  assert.deepEqual(scan.changes.errors.map((e) => e.message), ["Enter a valid email"]);
  assert.ok(scan.stateVersion > 0);
  await page.close();
});
