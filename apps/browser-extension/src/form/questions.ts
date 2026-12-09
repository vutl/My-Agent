/** Independent question handles. Page strings are data; choices always use exact option labels. */
import { optionLabel, questionLabel, rendered, sectionOf, visible } from "./dom";
import { Registry } from "./scan";
import { encode, owned, remember } from "./ownership";
import { closePopups, COMBOS, comboFamily, comboHasUncommittedInput, comboMultiple, comboOptions, comboRoot, comboSelections, fillText, openCombo, press, sleep, waitFor, widgetContextExclusions } from "./widgets";

export interface Question {
  ref: string;
  kind: "choice" | "text";
  input?: "text" | "number";
  fieldRefs?: string[];
  question: string;
  section: string;
  options: string[];
  multi: boolean;
  current: string[];
}
export interface JobContext {
  posting_id?: string; title?: string; company?: string; country?: string; city?: string; location?: string; text?: string;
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
    return { ref, kind: target.kind === "text" ? "text" : "choice",
      ...(target.kind === "text" ? { input: (root as HTMLInputElement).type === "number" ? "number" as const : "text" as const } : {}),
      question: questionLabel(target.controls, root), section: sectionOf(root), multi, current: selections(target), options: options(target) };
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
    const freshContext = await jobContext();
    if (JSON.stringify(freshContext) !== JSON.stringify(page)) return fail("stale");
    const initial = selections(target);
    let expectedCurrent = initial;
    const guard = () => epoch === this.epoch && location.href === page.url && usable(target.root)
      && target.controls.every((c) => c.isConnected && usable(c))
      && (target.kind !== "text" || !(target.root as HTMLInputElement).readOnly)
      && this.describe(expected.ref, target).question === expected.question
      && this.describe(expected.ref, target).section === expected.section
      && this.describe(expected.ref, target).multi === expected.multi
      && this.describe(expected.ref, target).kind === (expected.kind || "choice")
      && this.describe(expected.ref, target).input === expected.input
      && same(selections(target), expectedCurrent);
    if (!guard() || !same(initial, expected.current)) return fail("stale");
    if (!answer.length || new Set(answer).size !== answer.length || (!expected.multi && answer.length !== 1)
        || (target.kind !== "text" && answer.some((a) => !expected.options.includes(a)))) return fail("no_matching_option");
    if (initial.length && !owned(target.root, initial) || target.kind === "combo" && comboHasUncommittedInput(target.root)) return fail("user_value");
    if (target.kind === "text") {
      const control = target.root as HTMLInputElement | HTMLTextAreaElement;
      if (!answer[0].trim() || answer[0].length > 500 || (control.maxLength >= 0 && answer[0].length > control.maxLength)) return fail("invalid_value");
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

function privateText(value: string): string {
  for (const input of Array.from(document.querySelectorAll<HTMLInputElement>("input[type='email'], input[type='tel'], input[autocomplete='name'], input[autocomplete='street-address']"))) {
    if (input.value.length > 2) value = value.split(input.value).join("[private]");
  }
  return value.replace(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g, "[email]")
    .replace(/(?<!\w)\+?\d[\d ()-]{7,}\d/g, "[phone]");
}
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
          country: String(item.country_info?.en_name || item.country || location_.country || "") };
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
            country: String(address.addressCountry?.name || address.addressCountry || "") };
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
  for (const key of Object.keys(job) as (keyof JobContext)[]) {
    const value = job[key] || "";
    job[key] = (key === "posting_id" ? value : privateText(value)).slice(0, key === "text" ? 2000 : 500);
  }
  return { url: location.href, job };
}
