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

export function panelHarness(options = {}) {
  class Element {
    children = []; parentElement = null; listeners = new Map(); hidden = false; disabled = false;
    value = ""; style = {}; dataset = {}; ownText = "";
    set textContent(value) { this.ownText = value; this.children = []; }
    get textContent() { return this.ownText + this.children.map((node) => node.textContent).join(""); }
    setAttribute(name, value) { this[name] = value; } classList = { add() {}, remove() {} };
    append(...nodes) { for (const node of nodes) { node.parentElement = this; this.children.push(node); } }
    replaceChildren(...nodes) { this.textContent = ""; this.append(...nodes); }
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
  const question = { kind: "choice", ref: "q1", question: "Do you have the right to work?", section: "Authorization",
    options: ["Yes", "No"], current: [], multi: false };
  const snapshots = [], order = [], captureArrived = deferred();
  const questions = options.questions || [question];
  const current = new Map(questions.map((q) => [q.ref, q.current]));
  const discovered = () => options.discover ? options.discover(current) : questions;
  const answerRequests = [], answerBodies = [], saveRequests = [];
  const page = { url: "https://jobs.example/jobs/123/apply", job: { title: "Engineer", text: "Application" } };
  runInNewContext(script, {
    document: {
      getElementById: (id) => elements.get(id), body: new Element(),
      createElement: (tag) => Object.assign(new Element(), { tag }), createTextNode: (textContent) => Object.assign(new Element(), { textContent }),
    },
    setTimeout, TextEncoder,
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
            case "scan": return { title: "Apply", url: page.url, fields: options.fields?.(current) || [], frames: [] };
            case "fill": return { results: options.fill?.(message.actions) || [] };
            case "plan-sections": return { adapter: options.sections === false ? null : "test", items: [{ id: "test-section", auto: true, action: "fill", changes: [] }], sections: [] };
            case "apply-sections":
              onMessage({ type: "aya-progress", done: 1, total: 1 });
              return { results: [{ id: "test-section", outcome: "done", fields: [] }] };
            case "job-context": return structuredClone(page);
            case "capture-page": captureArrived.resolve(); return { url: page.url, title: "Application", html: "<html>Private</html>" };
            case "scan-questions": return discovered();
            case "read-options": return { ...discovered().find((q) => q.ref === message.ref), current: current.get(message.ref) };
            case "choose": order.push("write"); current.set(message.question.ref, message.answer); return { ok: true, reason: "verified" };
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
        case "/browser/profile-values": return { ok: true, json: async () => ({ values: options.values || {} }) };
        case "/browser/audit":
          audits.push(...JSON.parse(init.body).events);
          return { ok: true };
        case "/browser/answers": {
          const data = JSON.parse(init.body); answerRequests.push(data.questions); answerBodies.push(data);
          if (!options.holdAnswersAt || answerRequests.length === options.holdAnswersAt) arrived.resolve();
          if (!options.immediateAnswers && (!options.holdAnswersAt || answerRequests.length === options.holdAnswersAt)) await held.promise;
          return { ok: true, json: async () => ({ answers: typeof options.answers === "function" ? options.answers(data.questions)
            : options.answers || [{ ref: "q1", answer: ["Yes"], kind: "fact" }] }) };
        }
        case "/browser/answers/save":
          order.push("save"); saveRequests.push(JSON.parse(init.body));
          return { ok: !options.saveError, json: async () => options.saveError ? { detail: "storage unavailable" } : options.saveResult || { saved: true, applicable: true } };
        case "/browser/snapshot":
          snapshots.push(JSON.parse(init.body));
          return { ok: !options.snapshotError, json: async () => options.snapshotError ? { detail: "capture too large" } : { path: "career/form-corpus/jobs.example/20261209-010203.html" } };
        default: throw new Error(`unexpected request ${url}`);
      }
    },
  });
  return { elements, messages, audits, connected, arrived, held, snapshots, order, captureArrived, current, page, answerRequests, answerBodies, saveRequests,
    changeContext: (kind = "title") => { if (kind === "url") page.url += "?job=other"; else page.job[kind === "prose" ? "text" : kind === "posting" ? "posting_id" : "title"] = "Changed"; },
    navigate: () => onUpdated(7, { status: "loading", url: page.url + "?job=other" }) };
}

