// Exercise the real panel orchestration with in-process Chrome/HTTP boundaries. No browser or server.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const html = readFileSync(new URL("../src/sidepanel.html", import.meta.url), "utf8");
const script = readFileSync(new URL("../dist/sidepanel.js", import.meta.url), "utf8");
const deferred = () => {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
};

function panelHarness() {
  class Element {
    children = []; parentElement = null; listeners = new Map(); hidden = false; disabled = false;
    value = ""; textContent = ""; style = {}; classList = { add() {}, remove() {} };
    append(...nodes) { for (const node of nodes) { node.parentElement = this; this.children.push(node); } }
    replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
    addEventListener(type, fn) { this.listeners.set(type, fn); }
    get selectedOptions() { return this.children.filter((node) => node.value === this.value); }
    get visible() { return !this.hidden && (!this.parentElement || this.parentElement.visible); }
    click() {
      assert.ok(this.visible && !this.disabled, "user must be able to click the button");
      return this.listeners.get("click")?.();
    }
  }
  // Parse the actual markup hierarchy so a hidden ancestor hides Cancel just as it does in Chrome.
  const elements = new Map(), stack = [];
  for (const match of html.matchAll(/<(\/?)([a-z][\w-]*)\b([^>]*)>/gi)) {
    const [, end, tag, attrs] = match;
    if (end) { if (stack.at(-1)?.tag === tag) stack.pop(); continue; }
    const node = new Element(); node.tag = tag; node.hidden = /\bhidden\b/.test(attrs);
    stack.at(-1)?.append(node);
    const id = /\bid="([^"]+)"/.exec(attrs)?.[1];
    if (id) elements.set(id, node);
    if (!["meta", "link", "input", "img", "br"].includes(tag)) stack.push(node);
  }
  const connected = deferred(), arrived = deferred(), held = deferred();
  const messages = [], audits = [];
  let onUpdated, onMessage;
  const question = { ref: "q1", question: "Do you have the right to work?", section: "Authorization",
    options: ["Yes", "No"], current: [], multi: false };
  const page = { url: "https://jobs.example/jobs/123/apply", job: { title: "Engineer", text: "Application" } };
  runInNewContext(script, {
    document: {
      getElementById: (id) => elements.get(id), body: new Element(),
      createElement: () => new Element(), createTextNode: (textContent) => ({ textContent }),
    },
    location: { search: "?tab=7" }, URLSearchParams, crypto: { randomUUID: () => "test-run" },
    chrome: {
      storage: { local: { get: async () => ({ backend: "https://backend.example", token: "invented-token" }) } },
      runtime: { onMessage: { addListener(fn) { onMessage = fn; } } },
      tabs: {
        onUpdated: { addListener(fn) { onUpdated = fn; } },
        async sendMessage(tabId, message) {
          assert.equal(tabId, 7); messages.push(message);
          switch (message.type) {
            case "ping": return { ok: true, documentId: "original-document" };
            case "scan": return { title: "Apply", url: page.url, fields: [], frames: [] };
            case "plan-sections": return { adapter: "test", items: [{ id: "test-section", auto: true, action: "fill", changes: [] }], sections: [] };
            case "apply-sections":
              onMessage({ type: "aya-progress", done: 1, total: 1 });
              return { results: [{ id: "test-section", outcome: "done", fields: [] }] };
            case "job-context": return page;
            case "scan-questions": return [question];
            case "read-options": return question;
            case "choose": return { ok: true, reason: "verified" };
            default: return {};
          }
        },
      },
    },
    async fetch(url, init = {}) {
      switch (new URL(url).pathname) {
        case "/browser/ping": return { ok: true, json: async () => ({ profile: true }) };
        case "/browser/documents":
          return { ok: true, json: async () => { queueMicrotask(connected.resolve); return { documents: [] }; } };
        case "/browser/profile-entries": return { ok: true, json: async () => ({}) };
        case "/browser/audit":
          audits.push(...JSON.parse(init.body).events);
          return { ok: true };
        case "/browser/answers":
          arrived.resolve(); await held.promise;
          return { ok: true, json: async () => ({ answers: [{ ref: "q1", answer: ["Yes"], kind: "fact" }] }) };
        default: throw new Error(`unexpected request ${url}`);
      }
    },
  });
  return { elements, messages, audits, connected, arrived, held,
    navigate: () => onUpdated(7, { status: "loading", url: page.url + "?job=other" }) };
}

for (const navigate of [false, true]) {
  test(`delayed answers are discarded after ${navigate ? "navigation" : "a visible Cancel click"}`, { timeout: 2000 }, async () => {
    const panel = panelHarness();
    await panel.connected.promise;
    const running = panel.elements.get("fill-all").click();
    try {
      await panel.arrived.promise;
      assert.equal(panel.elements.get("fill-all").disabled, true);
      if (navigate) panel.navigate();
      else {
        assert.equal(panel.elements.get("cancel").visible, true, "Cancel stays visible after section progress finishes");
        panel.elements.get("cancel").click();
        assert.ok(panel.messages.some((message) => message.type === "cancel"));
      }
    } finally {
      panel.held.resolve();
      await running;
    }
    assert.equal(panel.elements.get("fill-all").disabled, false);
    assert.equal(panel.elements.get("cancel").visible, false);
    assert.ok(!panel.messages.some((message) => message.type === "choose"));
    assert.ok(!panel.audits.some((event) => event.action === "answer"));
    assert.equal(panel.elements.get("questions").children.length, 0);
  });
}
