/** Calls to the local Aya backend, from extension pages only (the token never reaches a web page). */

import { BODY_LIMIT, type Snapshot } from "./form/snapshot";
import type { Desired } from "./form/sections";
import type { PageContext, Question } from "./form/questions";

export interface AnswerSource { type: "profile" | "derived" | "saved"; label: string; }
/**
 * One answer. `guess` is confident (applied, listed under Check these); `suggest` is unsure (never applied
 * until the user presses Apply). A long-form draft is `guess`/`suggest` with `draft: true`.
 */
export interface Answer {
  ref: string; answer: string[]; kind: "fact" | "saved" | "guess" | "suggest" | "none"; reason: string; source?: string;
  why?: string; confidence?: "confident" | "unsure"; draft?: boolean; volatile?: boolean; sources?: AnswerSource[];
}
/** Earlier-pass answers sent as read-only context for sibling consistency (never evidence). */
export interface Answered { question: string; section: string; answer: string[]; }
export type Remember = "question" | "application";
export interface SaveResult { saved: boolean; applicable: boolean; reason?: string; }

export const FEATURES = ["reasoning"] as const;
export const ANSWERED_MAX = 60;
const ANSWER_BUDGET = 100000;
const cut = (text: string, max = 500) => text.slice(0, max);

/** Only keys that are set go on the wire; placeholder and limits only ever for text kinds. */
export function wireQuestion(q: Question) {
  const text = q.kind === "text";
  return {
    ref: q.ref, question: q.question, section: q.section, options: q.options, multi: q.multi, kind: q.kind || "choice",
    ...(q.input ? { input: q.input } : {}),
    ...(text && q.placeholder ? { placeholder: q.placeholder } : {}),
    ...(q.helper ? { helper: q.helper } : {}),
    ...(text && q.maxLength !== undefined ? { max_length: q.maxLength } : {}),
    ...(text && q.minLength !== undefined ? { min_length: q.minLength } : {}),
    ...(text && q.step !== undefined ? { step: q.step } : {}),
    ...(text && q.min !== undefined ? { min: q.min } : {}),
    ...(text && q.max !== undefined ? { max: q.max } : {}),
    ...(q.required ? { required: true } : {}),
  };
}
/** The pre-S3f question shape, for a backend that rejects the newer keys. */
export function legacyQuestion(q: Question) {
  return { ref: q.ref, question: q.question, section: q.section, options: q.options, multi: q.multi, kind: q.kind || "choice",
    ...(q.input ? { input: q.input === "textarea" ? "text" : q.input } : {}) };
}
function legacyContext(context: PageContext): PageContext {
  const { description: _description, ...job } = context.job;
  return { ...context, job };
}

/** An HTTP failure from Aya; `status` lets callers tell a contract mismatch (422) from other errors. */
export class BridgeError extends Error {
  constructor(message: string, readonly status: number, readonly detail?: unknown) { super(message); this.name = "BridgeError"; }
}
function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((item) => typeof item === "string" ? item
    : item && typeof item === "object" && "msg" in item ? [Array.isArray(item.loc) ? item.loc.join(".") : "", String(item.msg)].filter(Boolean).join(": ")
    : JSON.stringify(item)).join("; ");
  return detail === undefined || detail === null ? "" : JSON.stringify(detail);
}
/**
 * An older backend rejecting the newer shape: a 422 whose detail names unknown keys or unknown literal
 * values. Value errors (the answer budget, a too-long answer) are real failures and are not retried.
 */
const isContractError = (error: unknown) => error instanceof BridgeError && error.status === 422 && Array.isArray(error.detail)
  && error.detail.some((item) => item && typeof item === "object" && ["extra_forbidden", "literal_error"].includes((item as { type?: unknown }).type as string));

/** Keys the backend fills with defaults before it measures the body (model_dump_json writes them all). */
const JOB_DEFAULTS = { posting_id: "", title: "", company: "", country: "", city: "", location: "", text: "", description: "" };
const QUESTION_DEFAULTS = { input: null, placeholder: "", helper: "", max_length: null, min_length: null, step: null, min: null, max: null, required: null };
/** Python writes whole floats as "3.0" where JS writes "3": a few characters per numeric key. */
const FLOAT_SLACK = 12;
/** The body's length as the backend counts it, with every default field written out. */
export function backendSize(body: { job?: object; questions?: object[]; answered?: object[] } & Record<string, unknown>): number {
  const full = { ...body, job: { ...JOB_DEFAULTS, ...(body.job || {}) },
    questions: (body.questions || []).map((q) => ({ ...QUESTION_DEFAULTS, ...q })),
    answered: (body.answered || []).map((item) => ({ section: "", ...item })) };
  return JSON.stringify(full).length + FLOAT_SLACK * (body.questions || []).length;
}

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
      let detail = `${response.status}`, raw: unknown;
      try {
        raw = (await response.json()).detail;
        detail = detailText(raw) || detail;
      } catch {
        /* not JSON */
      }
      throw new BridgeError(detail, response.status, raw);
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

  private post(path: string, body: unknown): Promise<Response> {
    return this.call(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  }

  /**
   * Asks Aya for answers with the reasoning contract. `answered` is trimmed first (oldest out) when the
   * body, measured as the backend measures it, nears the budget. A contract 422 (an older backend that
   * rejects the new keys) is retried once in the old shape; other errors, the budget included, are raised.
   */
  async answers(context: PageContext, questions: Question[], answered: Answered[] = []): Promise<Answer[]> {
    const wire = questions.map(wireQuestion);
    let earlier = answered.slice(-ANSWERED_MAX).map((item) => ({ question: cut(item.question), section: cut(item.section),
      answer: item.answer.slice(0, 100).map((value) => cut(value)) }));
    const body = () => ({ ...context, questions: wire, features: [...FEATURES], ...(earlier.length ? { answered: earlier } : {}) });
    while (earlier.length && backendSize(body()) > ANSWER_BUDGET * 0.95) earlier = earlier.slice(1);
    try {
      return (await (await this.post("/browser/answers", body())).json()).answers;
    } catch (error) {
      if (!isContractError(error)) throw error;
      return (await (await this.post("/browser/answers", { ...legacyContext(context), questions: questions.map(legacyQuestion) })).json()).answers;
    }
  }

  /**
   * Saves a confirmed answer. "application" keeps it to this job (drafts, volatile answers). An older
   * backend (contract 422) gets the old shape; there an application save omits `remember`, which keeps job
   * scope. A value 422 (the answer itself is rejected) is raised as is.
   */
  async saveAnswer(context: PageContext, question: Question, answer: string[], remember: Remember = "question"): Promise<SaveResult> {
    try {
      return await (await this.post("/browser/answers/save", { ...context, question: wireQuestion(question), answer, remember })).json();
    } catch (error) {
      if (!isContractError(error)) throw error;
      return (await this.post("/browser/answers/save", { ...legacyContext(context), question: legacyQuestion(question), answer,
        ...(remember === "question" ? { remember } : {}) })).json();
    }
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
