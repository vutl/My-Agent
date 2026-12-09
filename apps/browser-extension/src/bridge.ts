/** Calls to the local Aya backend, from extension pages only (the token never reaches a web page). */

import { BODY_LIMIT, type Snapshot } from "./form/snapshot";
import type { Desired } from "./form/sections";
import type { PageContext, Question } from "./form/questions";
export interface Answer { ref: string; answer: string[]; kind: "fact" | "saved" | "guess" | "none"; reason: string; source?: string; }
const wireQuestion = (q: Question) => ({ ref: q.ref, question: q.question, section: q.section, options: q.options, multi: q.multi, kind: q.kind || "choice", ...(q.input ? { input: q.input } : {}) });

export interface Settings {
  backend: string;
  token: string;
}

export interface DocumentInfo {
  id: string;
  title: string;
  company: string;
  url: string;
  sha256: string;
  created_at?: string;
}

export const DEFAULT_BACKEND = "http://127.0.0.1:7777";

export async function loadSettings(): Promise<Settings> {
  const stored = await chrome.storage.local.get(["backend", "token"]);
  return { backend: (stored.backend as string) || DEFAULT_BACKEND, token: (stored.token as string) || "" };
}

export async function saveSettings(settings: Settings): Promise<void> {
  await chrome.storage.local.set({ backend: settings.backend.replace(/\/+$/, ""), token: settings.token.trim() });
}

export class Bridge {
  constructor(private settings: Settings) {}

  private async call(path: string, init: RequestInit = {}): Promise<Response> {
    const response = await fetch(this.settings.backend + path, {
      ...init,
      headers: { ...(init.headers || {}), Authorization: `Bearer ${this.settings.token}` },
    });
    if (!response.ok) {
      let detail = `${response.status}`;
      try {
        detail = (await response.json()).detail || detail;
      } catch {
        /* not JSON */
      }
      throw new Error(detail);
    }
    return response;
  }

  async ping(): Promise<{ ok: boolean; profile: boolean }> {
    return (await this.call("/browser/ping")).json();
  }

  async values(keys: string[]): Promise<Record<string, string>> {
    if (!keys.length) return {};
    const query = encodeURIComponent(keys.join(","));
    return (await (await this.call(`/browser/profile-values?keys=${query}`)).json()).values;
  }

  async entries(): Promise<Partial<Desired>> {
    return (await this.call("/browser/profile-entries")).json();
  }

  async answers(context: PageContext, questions: Question[]): Promise<Answer[]> {
    return (await (await this.call("/browser/answers", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...context, questions: questions.map(wireQuestion) }) })).json()).answers;
  }

  async saveAnswer(context: PageContext, question: Question, answer: string[]): Promise<{ saved: boolean; applicable: boolean }> {
    return (await this.call("/browser/answers/save", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...context, question: wireQuestion(question), answer, remember: "question" }) })).json();
  }

  async snapshot(capture: Snapshot): Promise<{ path: string }> {
    const body = JSON.stringify(capture);
    if (new TextEncoder().encode(body).length > BODY_LIMIT) throw new Error("Page exceeds capture request budget.");
    return (await this.call("/browser/snapshot", { method: "POST", headers: { "Content-Type": "application/json" }, body })).json();
  }

  async documents(): Promise<DocumentInfo[]> {
    return (await (await this.call("/browser/documents")).json()).documents;
  }

  async document(id: string): Promise<{ data: string; filename: string; sha256: string; size: number }> {
    const response = await this.call(`/browser/document?id=${encodeURIComponent(id)}`);
    const bytes = new Uint8Array(await response.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return {
      data: btoa(binary), size: bytes.length,
      filename: response.headers.get("X-Aya-Filename") || "Resume_CV.pdf",
      sha256: response.headers.get("X-Aya-Sha256") || "",
    };
  }

  async audit(events: Record<string, unknown>[]): Promise<void> {
    if (!events.length) return;
    await this.call("/browser/audit", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ events }),
    });
  }
}
