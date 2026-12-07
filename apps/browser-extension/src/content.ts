/**
 * Content script: injected on demand (side panel "Scan"), never on page load. It answers messages
 * from Aya's own extension pages only; the page cannot talk to it. It never calls the backend:
 * values and CV bytes arrive in the messages, so the pairing token never enters a page.
 */

import { Actor } from "./form/act";
import { Registry } from "./form/scan";
import type { FillAction } from "./form/types";

type Message =
  | { type: "scan" }
  | { type: "fill"; actions: FillAction[] }
  | { type: "upload"; ref: string; data: string; filename: string; mime: string }
  | { type: "highlight"; refs: { ref: string; state: "todo" | "done" | "error" }[] }
  | { type: "clear-highlight" };

const COLORS = { todo: "#e8a33d", done: "#3aa76d", error: "#d64545" };

function install() {
  const registry = new Registry();
  const actor = new Actor(registry);
  const outlined = new Map<HTMLElement, string>();
  new MutationObserver(() => registry.stateVersion++).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true, attributeFilter: ["aria-invalid", "hidden", "disabled"],
  });

  function clearHighlight() {
    for (const [element, previous] of outlined) element.style.outline = previous;
    outlined.clear();
  }

  async function handle(message: Message): Promise<unknown> {
    switch (message.type) {
      case "scan":
        return registry.scan();
      case "fill": {
        const results = [];
        for (const action of message.actions) results.push(await actor.fill(action));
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

if (!(globalThis as unknown as { __ayaForm?: unknown }).__ayaForm) install();
