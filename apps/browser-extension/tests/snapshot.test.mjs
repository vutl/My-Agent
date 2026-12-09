import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import { panelHarness } from "./panel-harness.mjs";

async function moduleFor(path) {
  const { outputFiles } = await build({ entryPoints: [path], bundle: true, format: "esm", write: false });
  return import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);
}
const { Bridge } = await moduleFor("src/bridge.ts");

test("serialized capture budget uses UTF-8 and JSON overhead before any request", async () => {
  const bridge = new Bridge({ backend: "https://unused.invalid", token: "invented" });
  // Each quote occupies two bytes once serialized; a raw HTML-only check misses this.
  await assert.rejects(bridge.snapshot({ url: "https://host/", title: "", html: '"'.repeat(2_500_001) }), /request budget/);
  await assert.rejects(bridge.snapshot({ url: "https://host/", title: "", html: "한".repeat(1_666_667) }), /request budget/);
});

for (const delay of [false, true]) {
  test(`panel captures ${delay ? "after three seconds" : "immediately"} and returns the relative private path`, async () => {
    const panel = panelHarness(); await panel.connected.promise;
    const start = Date.now();
    await panel.elements.get(delay ? "capture-delay" : "capture-now").click();
    assert.equal(panel.snapshots.length, 1);
    if (delay) assert.ok(Date.now() - start >= 3000);
    assert.match(panel.elements.get("status").textContent, /career\/form-corpus\/jobs.example\/20261209-010203.html/);
    assert.ok(!panel.messages.some((m) => ["scan", "choose", "read-options", "apply-sections"].includes(m.type)), "capturing never interacts with controls");
  });
}

for (const reason of ["cancel", "navigate", "url"]) {
  test(`delayed capture rejects ${reason} before sending HTML`, async () => {
    const panel = panelHarness(); await panel.connected.promise;
    const running = panel.elements.get("capture-delay").click();
    await panel.captureArrived.promise;
    if (reason === "cancel") panel.elements.get("cancel").click();
    if (reason === "navigate") panel.navigate();
    if (reason === "url") panel.page.url += "?other";
    await running;
    assert.equal(panel.snapshots.length, 0);
    assert.match(panel.elements.get("status").textContent, /[Cc]ancel|[Nn]avigat|changed/);
  });
}

test("panel reports capture persistence failure without claiming a saved path", async () => {
  const panel = panelHarness({ snapshotError: true }); await panel.connected.promise;
  await panel.elements.get("capture-now").click();
  assert.match(panel.elements.get("status").textContent, /capture too large/);
  assert.equal(panel.elements.get("status").className, "status error");
});


test("capture sanitizes a clone, preserves an open menu and enforces the HTML UTF-8 boundary", async () => {
  const { chromium } = await import("playwright-core");
  const { blockExternal, chromiumPath, ROOT } = await import("./helpers.mjs");
  const { join } = await import("node:path");
  const browser = await chromium.launch({ executablePath: chromiumPath(), headless: true });
  try {
    const page = await browser.newPage(); await blockExternal(page);
    await page.route("https://capture.invalid/form", (route) => route.fulfill({ contentType: "text/html", body: `<!doctype html><title>Private</title>
      <input type="password" value="secret-password"><input type="hidden" value="secret-token"><input type="file" value="secret-file">
      <script>window.fixtureScript = true</script><noscript>fallback</noscript><iframe src="about:blank"></iframe>
      <style id="large"></style><label>Which option?</label><div role="listbox"><div role="option">Open option</div></div>` }));
    await page.goto("https://capture.invalid/form");
    await page.addScriptTag({ path: join(ROOT, "dist/content.js") });
    const result = await page.evaluate(async () => {
      document.getElementById("large").textContent = "한".repeat(70_000);
      const source = document.documentElement.outerHTML;
      let events = 0;
      for (const name of ["focus", "blur", "click", "change"]) document.addEventListener(name, () => events++, true);
      const capture = await window.__ayaForm.handle({ type: "capture-page" });
      return { capture, unchanged: source === document.documentElement.outerHTML, events, open: !!document.querySelector("[role=listbox]") };
    });
    assert.ok(result.unchanged && result.open); assert.equal(result.events, 0);
    assert.ok(result.capture.html.includes('role="listbox"') && result.capture.html.includes("Open option"));
    assert.ok(!/secret-password|secret-token|secret-file|<script|<noscript|<iframe/.test(result.capture.html));
    assert.ok(result.capture.html.includes('<style id="large"></style>'));
    assert.deepEqual(await page.evaluate(async () => {
      document.body.replaceChildren(); document.head.replaceChildren();
      const base = await window.__ayaForm.handle({ type: "capture-page" });
      const remaining = 4_800_000 - new TextEncoder().encode(base.html).length;
      document.body.textContent = "한".repeat(Math.floor(remaining / 3)) + "a".repeat(remaining % 3);
      const exact = await window.__ayaForm.handle({ type: "capture-page" });
      document.body.append("한");
      let rejected = false;
      try { await window.__ayaForm.handle({ type: "capture-page" }); } catch { rejected = true; }
      return [new TextEncoder().encode(exact.html).length, rejected];
    }), [4_800_000, true]);
  } finally { await browser.close(); }
});
