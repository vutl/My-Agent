/** Independent question handles. Page strings are data; choices always use exact option labels. */
import { helperText, optionLabel, privateText, questionLabel, rendered, requiredMark, sectionOf, titleNear, visible } from "./dom";
import { answerCap } from "./limits";
import { sameJob } from "./job";
import { errorOf, Registry } from "./scan";
import { encode, owned, remember } from "./ownership";
import { closePopups, COMBOS, comboFamily, comboHasUncommittedInput, comboMultiple, comboOptions, comboRoot, comboSelections, fillText, openCombo, press, sleep, waitFor, widgetContextExclusions } from "./widgets";

export interface Question {
  ref: string;
  kind: "choice" | "text";
  input?: "text" | "number" | "textarea";
  fieldRefs?: string[];
  question: string;
  section: string;
  options: string[];
  multi: boolean;
  current: string[];
  /** Text kinds only: the field's placeholder (≤300) and its own limits, clamped to the answer cap. */
  placeholder?: string;
  maxLength?: number;
  minLength?: number;
  step?: number;
  min?: number;
  max?: number;
  /** Any kind: hint/counter text next to the field (≤500) and a required mark. */
  helper?: string;
  required?: boolean;
}
export interface JobContext {
  posting_id?: string; title?: string; company?: string; country?: string; city?: string; location?: string; text?: string;
  /** The JobPosting description as plain text (≤4000); `text` stays the visible page text. */
  description?: string;
}

export interface PageContext { url: string; job: JobContext; }
interface Target { root: HTMLElement; controls: HTMLElement[]; kind: "select" | "group" | "combo" | "text"; }
export interface ChoiceResult { ok: boolean; reason: string; }
const squeeze = (s: string) => s.replace(/\s+/g, " ").trim();
const same = (a: string[], b: string[]) => encode([...a].sort()) === encode([...b].sort());
const popupOptions = comboOptions;
function selections(target: Target): string[] {
  if (target.kind === "text") { const value = (target.root as HTMLInputElement).value; return value ? [value] : []; }
  if (target.kind === "select") return Array.from((target.root as HTMLSelectElement).selectedOptions)
    .filter((o) => o.value && !o.disabled && !/^select|^choose|^-+$|^please /i.test(o.text.trim())).map((o) => o.text.trim());
  if (target.kind === "group") return (target.controls as HTMLInputElement[]).filter((c) => c.checked).map(optionLabel);
  const current = comboSelections(target.root);
  if (target.root instanceof HTMLInputElement || comboFamily(target.root).displays.length) return current;
  return current.filter((text) => !/^(?:please )?(?:choose|select)(?: an? (?:option|value))?[.\u2026\s]*$/i.test(text));
}
function options(target: Target): string[] {
  if (target.kind === "text") return [];
  if (target.kind === "select") return Array.from((target.root as HTMLSelectElement).options)
    .filter((o) => o.value && !o.disabled).map((o) => o.text.trim());
  if (target.kind === "group") return target.controls.map(optionLabel);
  return popupOptions(target.root).map(optionLabel);
}
function usable(element: HTMLElement): boolean {
  return element.isConnected && !element.closest(".createFormSection-mutiple, .resumeEditForm-item, .ud__select-disabled, .ud-select-disabled, .ant-select-disabled, [hidden], [inert], [aria-disabled='true'], [aria-hidden='true']")
    && !element.querySelector("input[role='combobox']:disabled")
    && !(element as HTMLInputElement).disabled && visible(element);
}

function textInput(root: HTMLElement): "text" | "number" | "textarea" {
  return root instanceof HTMLTextAreaElement ? "textarea" : (root as HTMLInputElement).type === "number" ? "number" : "text";
}
/** Wire value for step="any": not a whole number, so the backend accepts decimal answers. */
export const ANY_STEP = 0.000001;
const attrNumber = (element: Element, name: string) => {
  const raw = element.getAttribute(name);
  const value = raw === null || raw.trim() === "" ? NaN : Number(raw);
  return Number.isFinite(value) ? value : undefined;
};
/** Placeholder and limits of a text field. Lengths are clamped to the answer cap; min > max drops min. */
function textLimits(control: HTMLInputElement | HTMLTextAreaElement): Partial<Question> {
  const out: Partial<Question> = {};
  const cap = answerCap(textInput(control));
  const placeholder = privateText((control.getAttribute("placeholder") || "").replace(/\s+/g, " ").trim()).slice(0, 300);
  if (placeholder) out.placeholder = placeholder;
  if (control.maxLength >= 0) out.maxLength = Math.min(control.maxLength, cap);
  if (control.minLength > 0 && (out.maxLength === undefined || control.minLength <= out.maxLength)) out.minLength = Math.min(control.minLength, cap);
  if (control instanceof HTMLInputElement && control.type === "number") {
    for (const name of ["step", "min", "max"] as const) {
      // step="any" allows any decimal: sent as a tiny non-integer step (a missing step means whole numbers).
      const value = name === "step" && /^\s*any\s*$/i.test(control.getAttribute("step") || "") ? ANY_STEP : attrNumber(control, name);
      if (value !== undefined && (name !== "step" || value > 0)) out[name] = value;
    }
  }
  return out;
}

export class Questions {
  private ids = new WeakMap<Element, string>();
  private targets = new Map<string, Target>();
  private sequence = 0;
  private epoch = 0;
  private blocked = false;
  constructor(private registry: Registry) {}
  cancel(): void { this.epoch++; }
  begin(): void { this.epoch++; }
  private ref(root: Element): string {
    let id = this.ids.get(root);
    if (!id) { id = `q${++this.sequence}`; this.ids.set(root, id); }
    return id;
  }
  private describe(ref: string, target: Target): Question {
    const root = target.root;
    const multi = target.kind === "text" ? false : target.kind === "select" ? (root as HTMLSelectElement).multiple
      : target.kind === "group" ? (target.controls[0] as HTMLInputElement).type === "checkbox"
      : comboMultiple(root);
    const question = questionLabel(target.controls, root);
    const listed = options(target);
    const near = titleNear(root);
    const result: Question = { ref, kind: target.kind === "text" ? "text" : "choice",
      ...(target.kind === "text" ? { input: textInput(root) } : {}),
      question, section: sectionOf(root) || (near && near !== question ? near : ""), multi, current: selections(target), options: listed };
    if (target.kind === "text") Object.assign(result, textLimits(root as HTMLInputElement | HTMLTextAreaElement));
    const helper = helperText(target.controls, question, errorOf(root), listed, root);
    if (helper) result.helper = helper;
    if (requiredMark(target.controls, question, root)) result.required = true;
    return result;
  }

  scan(): Question[] {
    const scan = this.registry.scan();
    const resolved = new Set<Element>();
    for (const field of scan.fields.filter((f) => f.key)) {
      for (const control of this.registry.targets.get(field.ref) || []) resolved.add(control);
    }
    const result: Question[] = [];
    const seen = new Set<Element>();
    const groups = new Map<string, HTMLInputElement[]>();
    for (const input of Array.from(document.querySelectorAll<HTMLInputElement>("input[type='radio'], input[type='checkbox']"))) {
      if (!usable(input) || resolved.has(input)) continue;
      const form = input.form || document.body;
      const groupKey = `${this.ref(form)}:${input.type}:${input.name || this.ref(input)}`;
      groups.set(groupKey, [...(groups.get(groupKey) || []), input]);
    }
    const add = (target: Target) => {
      if (!usable(target.root) || resolved.has(target.root) || target.controls.some((c) => resolved.has(c))) return;
      const ref = this.ref(target.root);
      const question = this.describe(ref, target);
      if (!question.question || (!["combo", "text"].includes(target.kind) && !question.options.length)) return;
      question.fieldRefs = [...this.registry.targets].filter(([, controls]) => controls.some((c) => target.controls.includes(c) || target.root.contains(c))).map(([id]) => id);
      this.targets.set(ref, target); result.push(question);
    };
    for (const root of Array.from(document.querySelectorAll<HTMLElement>(`select, ${COMBOS}`))) {
      const normal = root.tagName === "SELECT" ? root : comboRoot(root) as HTMLElement;
      if (seen.has(normal)) continue;
      seen.add(normal);
      // Skip S2 inputs nested inside a custom picker too.
      if (Array.from(resolved).some((e) => normal.contains(e))) continue;
      add({ root: normal, controls: [normal], kind: normal.tagName === "SELECT" ? "select" : "combo" });
    }
    for (const controls of groups.values()) add({ root: controls[0], controls, kind: "group" });
    for (const input of document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input:not([type]), input[type='text'], input[type='number'], textarea")) {
      if (input.readOnly || input.closest(COMBOS) || comboFamily(input).root !== input
          || input.autocomplete && /password|cc-|one-time-code/.test(input.autocomplete)) continue;
      add({ root: input, controls: [input], kind: "text" });
    }
    return result.sort((a, b) => this.targets.get(a.ref)!.root.compareDocumentPosition(this.targets.get(b.ref)!.root)
      & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1).slice(0, 60);
  }
  async readOptions(ref: string): Promise<Question | null> {
    const target = this.targets.get(ref);
    if (!target || !usable(target.root) || this.blocked) return null;
    if (target.kind === "text") return this.describe(ref, target);
    const epoch = this.epoch, url = location.href, before = selections(target);
    try {
      if (target.kind === "combo") {
        if (!(await closePopups())) { this.blocked = true; return null; }
        if (epoch !== this.epoch || url !== location.href) return null;
        openCombo(target.root);
        await waitFor(() => popupOptions(target.root).length, 1500);
      }
      if (epoch !== this.epoch || url !== location.href || !usable(target.root) || !same(before, selections(target))) return null;
      const result = this.describe(ref, target);
      return result.options.length && result.options.length <= 100 && result.options.every((o) => o.length <= 1000)
        && new Set(result.options).size === result.options.length ? result : null;
    } finally {
      if (!(await closePopups())) this.blocked = true;
    }
  }
  async choose(expected: Question, answer: string[], page: PageContext, _confirmed = false): Promise<ChoiceResult> {
    const target = this.targets.get(expected.ref);
    const fail = (reason: string): ChoiceResult => ({ ok: false, reason });
    if (!target || this.blocked) return fail("stale");
    const epoch = this.epoch;
    // Same job, not the same page text: a live counter next to a field Aya just wrote must not stale the rest.
    if (!sameJob(await jobContext(), page)) return fail("stale");
    const initial = selections(target);
    let expectedCurrent = initial;
    // Helper text is not compared: counters change while the user types.
    const unchanged = (now: Question) => now.question === expected.question && now.section === expected.section
      && now.multi === expected.multi && now.kind === (expected.kind || "choice") && now.input === expected.input
      && now.maxLength === expected.maxLength && !!now.required === !!expected.required;
    const guard = () => epoch === this.epoch && location.href === page.url && usable(target.root)
      && target.controls.every((c) => c.isConnected && usable(c))
      && (target.kind !== "text" || !(target.root as HTMLInputElement).readOnly)
      && unchanged(this.describe(expected.ref, target))
      && same(selections(target), expectedCurrent);
    if (!guard() || !same(initial, expected.current)) return fail("stale");
    if (!answer.length || new Set(answer).size !== answer.length || (!expected.multi && answer.length !== 1)
        || (target.kind !== "text" && answer.some((a) => !expected.options.includes(a)))) return fail("no_matching_option");
    if (initial.length && !owned(target.root, initial) || target.kind === "combo" && comboHasUncommittedInput(target.root)) return fail("user_value");
    if (target.kind === "text") {
      const control = target.root as HTMLInputElement | HTMLTextAreaElement;
      // One line-ending form, so a CRLF answer reads back exactly as written.
      answer = [answer[0].replace(/\r\n?/g, "\n")];
      const cap = answerCap(textInput(control));
      if (!answer[0].trim() || answer[0].length > cap || (control.maxLength >= 0 && answer[0].length > control.maxLength)
          || (control.minLength > 0 && answer[0].length < control.minLength)) return fail("invalid_value");
      if (control instanceof HTMLInputElement && control.type === "number") {
        if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(answer[0]) || !Number.isFinite(Number(answer[0]))) return fail("invalid_value");
        const probe = control.cloneNode() as HTMLInputElement;
        probe.value = answer[0];
        if (!probe.checkValidity()) return fail("invalid_value");
      }
      if (!same(initial, answer)) {
        const result = await fillText(control, answer[0], guard);
        if (!result.ok) return fail(result.reason);
      }
      if (epoch !== this.epoch || location.href !== page.url || !usable(control) || !same(selections(target), answer)) return fail("stale");
      remember(target.root, answer);
      return { ok: true, reason: "verified" };
    }
    if (same(initial, answer)) return { ok: true, reason: "verified" };
    try {
      if (!(await closePopups()) || !guard()) return fail("stale");
      if (target.kind === "combo") {
        openCombo(target.root);
        await waitFor(() => popupOptions(target.root).length, 1500);
      }
      if (!guard() || !same(options(target), expected.options)) return fail("stale");
      if (target.kind === "select") {
        const select = target.root as HTMLSelectElement;
        for (const option of Array.from(select.options)) option.selected = answer.includes(option.text.trim());
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
      } else if (target.kind === "group") {
        for (const control of target.controls as HTMLInputElement[]) {
          if (!guard()) return fail("stale");
          const chosen = answer.includes(optionLabel(control));
          if (control.checked !== chosen) {
            const label = optionLabel(control);
            const next = expected.multi ? (chosen ? [...expectedCurrent, label] : expectedCurrent.filter((a) => a !== label)) : [label];
            press(control);
            if (!same(selections(target), next)) return fail("readback_mismatch");
            expectedCurrent = next;
            remember(target.root, next);
          }
        }
      } else {
        const clicks = expected.multi ? [...initial.filter((a) => !answer.includes(a)), ...answer.filter((a) => !initial.includes(a))] : answer;
        for (const label of clicks) {
          if (!guard()) return fail("stale");
          if (!popupOptions(target.root).length) {
            openCombo(target.root);
            await waitFor(() => popupOptions(target.root).length, 1500);
          }
          if (!guard() || !same(options(target), expected.options)) return fail("stale");
          const option = popupOptions(target.root).find((e) => optionLabel(e) === label);
          if (!option) return fail("no_matching_option");
          const next = expected.multi ? (expectedCurrent.includes(label) ? expectedCurrent.filter((a) => a !== label) : [...expectedCurrent, label]) : [label];
          press(option);
          if (!(await waitFor(() => same(selections(target), next), 1200))) return fail("readback_mismatch");
          expectedCurrent = next;
          remember(target.root, next); // only verified partial writes, safe to resume multi-selects
          await sleep(30);
        }
      }
      if (!(await waitFor(() => same(selections(target), answer), 1200))) return fail("readback_mismatch");
      if (epoch !== this.epoch || location.href !== page.url || !usable(target.root)) return fail("stale");
      remember(target.root, selections(target));
      return { ok: true, reason: "verified" };
    } finally {
      if (!(await closePopups())) { this.blocked = true; return fail("popup_open"); }
    }
  }
}

/** Posting HTML as plain text, parsed in an inert document (no scripts run, nothing loads). */
function plainText(value: unknown): string {
  if (typeof value !== "string" || !value.trim()) return "";
  const html = value.replace(/<(?:br|\/p|\/li|\/div|\/h[1-6]|\/tr)\b[^>]*>/gi, "$& ");
  const inert = document.implementation?.createHTMLDocument?.("");
  if (!inert) return squeeze(html.replace(/<[^>]*>/g, " "));
  const box = inert.createElement("div");
  box.innerHTML = html;
  return squeeze(box.textContent || "");
}
const describedText = (...values: unknown[]) => values.map(plainText).filter(Boolean).join(" ");

export async function jobContext(endpoint = ""): Promise<PageContext> {
  const pageUrl = location.href;
  const posting = /^\/resume\/([^/]+)\/apply\/?$/.exec(location.pathname)?.[1] || "";
  let job: JobContext = {};
  const supplied = endpoint || document.querySelector<HTMLElement>("[data-job-endpoint]")?.dataset.jobEndpoint
    || (posting ? `/api/v1/job/posts/${encodeURIComponent(posting)}?portal_type=6&with_recommend=false` : "");
  if (supplied) {
    const url = new URL(supplied, location.href);
    if (url.origin !== location.origin) throw new Error("job endpoint must be same origin");
    try {
      const response = await fetch(url.href, { credentials: "same-origin" });
      if (response.ok) {
        const raw = await response.json();
        const item = raw.data?.job_post_detail || raw.data?.job_post || raw.data || raw;
        const location_ = item.job_location || item.location || {};
        job = { posting_id: String(item.id || item.posting_id || posting), title: String(item.title || ""),
          company: String(item.company?.name || item.company || ""),
          city: String(item.city_info?.en_name || item.city || location_.city || ""),
          country: String(item.country_info?.en_name || item.country || location_.country || ""),
          description: describedText(item.description, item.requirement) };
      }
    } catch { /* endpoint failures leave page/structured-data fallback available */ }
    if (location.href !== pageUrl) throw new Error("job context changed");
  }
  if (!Object.keys(job).length) {
    for (const script of Array.from(document.querySelectorAll("script[type='application/ld+json']"))) {
      try {
        const parsed = JSON.parse(script.textContent || "{}");
        const items = Array.isArray(parsed) ? parsed : parsed["@graph"] || [parsed];
        const item = items.find((v: Record<string, unknown>) => v["@type"] === "JobPosting");
        if (item) {
          const address = item.jobLocation?.address || {};
          job = { posting_id: String(item.identifier?.value || ""), title: String(item.title || ""),
            company: String(item.hiringOrganization?.name || ""), city: String(address.addressLocality || ""),
            country: String(address.addressCountry?.name || address.addressCountry || ""),
            description: describedText(item.description) };
          break;
        }
      } catch { /* invalid structured data stays unresolved */ }
    }
  }
  job.posting_id ||= posting;
  job.title ||= document.title.slice(0, 500);
  // Remove widget display values as well as native controls, before gathering visible text.
  const excluded = widgetContextExclusions();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const parts: string[] = [];
  let count = 0;
  for (let node = walker.nextNode(); node && count < 6000; node = walker.nextNode()) {
    const parent = node.parentElement;
    if (!parent || parent.closest("input, select, textarea, button, script, style, .resumeEditForm-item, .ud__select__dropdown, .ud__select-dropdown, .ud-select-dropdown, [role='option'], [role='listbox']")
        || excluded.some((e) => e.contains(parent)) || !rendered(parent)) continue;
    parts.push(node.textContent || ""); count += node.textContent?.length || 0;
  }
  job.text = privateText(squeeze(parts.join(" "))).slice(0, 2000);
  if (!job.description) delete job.description;
  for (const key of Object.keys(job) as (keyof JobContext)[]) {
    const value = job[key] || "";
    job[key] = (key === "posting_id" ? value : privateText(value)).slice(0, key === "text" ? 2000 : key === "description" ? 4000 : 500);
  }
  return { url: location.href, job };
}
