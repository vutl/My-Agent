/**
 * Content script: injected on demand (side panel "Scan"), never on page load. It answers messages
 * from Aya's own extension pages only; the page cannot talk to it. It never calls the backend:
 * values and CV bytes arrive in the messages, so the pairing token never enters a page.
 */

import { capturePage } from "./form/snapshot";
import { Actor } from "./form/act";
import { Registry } from "./form/scan";
import { apply, cancel, Desired, plan } from "./form/sections";
import { jobContext, PageContext, Question, Questions } from "./form/questions";
import type { FillAction } from "./form/types";

type Message =
  | { type: "capture-page" }
  | { type: "scan-questions" }
  | { type: "read-options"; ref: string }
  | { type: "choose"; question: Question; answer: string[]; context: PageContext; confirmed?: boolean }
  | { type: "job-context"; endpoint?: string }
  | { type: "begin-run"; run: string }
  | { type: "scan" }
  | { type: "fill"; actions: FillAction[] }
  | { type: "upload"; ref: string; data: string; filename: string; mime: string }
  | { type: "highlight"; refs: { ref: string; state: "todo" | "done" | "error" }[] }
  | { type: "clear-highlight" }
  | { type: "plan-sections"; desired: Partial<Desired> }
  | { type: "apply-sections"; desired: Partial<Desired>; ids: string[]; confirmed: string[] }
  | { type: "cancel" }
  | { type: "ping" };

const COLORS = { todo: "#e8a33d", done: "#3aa76d", error: "#d64545" };

function install() {
  const registry = new Registry();
  const actor = new Actor(registry);
  const questions = new Questions(registry);
  const documentId = crypto.randomUUID();
  let run = "";
  let runUrl = location.href;
  const outlined = new Map<HTMLElement, string>();
  new MutationObserver(() => registry.stateVersion++).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true, attributeFilter: ["aria-invalid", "hidden", "disabled"],
  });

  function clearHighlight() {
    for (const [element, previous] of outlined) element.style.outline = previous;
    outlined.clear();
  }

  async function handle(message: Message & { documentId?: string; run?: string }): Promise<unknown> {
    if (message.documentId && message.documentId !== documentId) throw new Error("stale document");
    if (message.run && message.type !== "begin-run" && (message.run !== run || runUrl !== location.href)) throw new Error("cancelled run");
    switch (message.type) {
      case "begin-run":
        run = message.run;
        runUrl = location.href;
        questions.begin();
        return { ok: true };
      case "capture-page": return capturePage();
      case "scan-questions": return questions.scan();
      case "read-options": return questions.readOptions(message.ref);
      case "choose": return questions.choose(message.question, message.answer, message.context, message.confirmed);
      case "job-context": return jobContext(message.endpoint);
      case "scan":
        return registry.scan();
      case "fill": {
        const results = [];
        for (const action of message.actions) {
          if (message.run && (message.run !== run || location.href !== runUrl)) break;
          results.push(await actor.fill(action));
        }
        return { results, stateVersion: registry.stateVersion };
      }
      case "upload": {
        const bytes = Uint8Array.from(atob(message.data), (char) => char.charCodeAt(0));
        return { results: [await actor.upload(message.ref, bytes, message.filename, message.mime)] };
      }
      case "highlight":
        clearHighlight();
        for (const { ref, state } of message.refs) {
          const controls = registry.targets.get(ref) || [];
          const target = (controls[0] as HTMLInputElement)?.labels?.[0] && controls[0].getClientRects().length === 0
            ? (controls[0] as HTMLInputElement).labels![0] : controls[0];
          if (!target) continue;
          if (!outlined.has(target)) outlined.set(target, target.style.outline);
          target.style.outline = `2px solid ${COLORS[state]}`;
        }
        return { ok: true };
      case "clear-highlight":
        clearHighlight();
        return { ok: true };
      case "plan-sections":
        return plan(message.desired);
      case "apply-sections":
        return { results: await apply(message.desired, message.ids, message.confirmed, report) };
      case "cancel":
        cancel();
        questions.cancel();
        run = "";
        return { ok: true };
      case "ping":
        return { ok: true, documentId };
    }
  }

  function report(done: number, total: number, label: string) {
    if (typeof chrome !== "undefined" && chrome.runtime?.sendMessage) {
      chrome.runtime.sendMessage({ type: "aya-progress", done, total, label }).catch(() => undefined);
    }
  }

  const api = { handle, registry };
  (globalThis as unknown as { __ayaForm: typeof api }).__ayaForm = api;

  if (typeof chrome !== "undefined" && chrome.runtime?.onMessage) {
    chrome.runtime.onMessage.addListener((message: Message, sender, respond) => {
      if (sender.id !== chrome.runtime.id || sender.tab) return false;      // only Aya's extension pages
      handle(message).then(respond, (error) => respond({ error: String(error) }));
      return true;
    });
  }
}

// The panel injects this file only when no live copy answers its ping (see sidepanel `send`), so
// installing unconditionally replaces an orphaned copy from before an extension reload.
install();
