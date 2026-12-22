// Static scans only. Captured closed menus expose no options; micro1.test mounts the real widgets.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { chromium } from "playwright-core";
import { blockExternal, chromiumPath, ROOT } from "./helpers.mjs";

function expectations(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => entry.isDirectory()
    ? expectations(join(directory, entry.name)) : entry.name.endsWith(".expect.json") ? [join(directory, entry.name)] : []);
}
const files = expectations(join(ROOT, "fixtures"));
if (process.env.AYA_FORM_CORPUS) {
  const extra = expectations(process.env.AYA_FORM_CORPUS);
  assert.ok(extra.length, "AYA_FORM_CORPUS must contain sibling .expect.json files"); files.push(...extra);
}
let browser;
before(async () => { browser = await chromium.launch({ executablePath: chromiumPath(), headless: true }); });
after(async () => { await browser?.close(); });
for (const file of files) {
  test(`ordered static form corpus: ${file}`, async () => {
    const page = await browser.newPage();
    try {
      await blockExternal(page);
      // Disable all captured scripts. Captures are private, untrusted HTML, even during tests.
      await page.route("https://corpus.invalid/form", (route) => route.fulfill({
        headers: file.startsWith(join(ROOT, "fixtures")) ? {} : { "Content-Security-Policy": "script-src 'none'; connect-src 'none'; frame-src 'none'; img-src 'none'; style-src 'unsafe-inline'" },
        contentType: "text/html", body: readFileSync(file.replace(/\.expect\.json$/, ".html"), "utf8"),
      }));
      await page.goto("https://corpus.invalid/form");
      await page.evaluate((source) => (0, eval)(source), readFileSync(join(ROOT, "dist/content.js"), "utf8"));
      const expected = JSON.parse(readFileSync(file, "utf8"));
      if (!Array.isArray(expected)) {
        const scan = await page.evaluate(() => window.__ayaForm.handle({ type: "scan" }));
        assert.deepEqual(scan.fields.map(({ id, kind, key, disabled }) => ({ id, kind, key, disabled })), expected.fields);
      }
      const result = await page.evaluate(() => window.__ayaForm.handle({ type: "scan-questions" }));
      const wanted = Array.isArray(expected) ? expected : expected.questions;
      // Newer keys (input, placeholder, helper, limits, required, section) are compared only where an expectation lists them.
      const keys = (index) => [...new Set(["question", "kind", "options", ...Object.keys(wanted[index] || {})])];
      assert.deepEqual(result.map((q, index) => Object.fromEntries(keys(index).map((key) => [key, q[key]]))), wanted);
    } finally { await page.close(); }
  });
}
