/** Independent question handles. Page strings are data; choices always use exact option labels. */
import { labelOf, rendered, sectionOf, textOf, visible } from "./dom";
import { Registry } from "./scan";
import { encode, owned, remember } from "./ownership";
import { closePopups, comboRoot, comboText, comboTrigger, listboxOf, press, shown, sleep, waitFor } from "./widgets";

export interface Question {
  ref: string;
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
interface Target { root: HTMLElement; controls: HTMLElement[]; kind: "select" | "group" | "combo"; }
export interface ChoiceResult { ok: boolean; reason: string; }
const COMBOS = ".ud__select, .ud-select, .ant-select, .atsx-select, [role='combobox']";
const OPTION_SELECTOR = "[role='option'], .ud__select__list__item, .ud__select-item-option, .ud__select-dropdown-menu-item, .ud-select-item-option, .ant-select-item-option, .atsx-select-dropdown-menu-item";
const squeeze = (s: string) => s.replace(/\s+/g, " ").trim();
const same = (a: string[], b: string[]) => encode([...a].sort()) === encode([...b].sort());

function fullLabel(root: HTMLElement): string {
  const labelText = (element: Element | null) => element?.getAttribute("title") || element?.querySelector("[title]")?.getAttribute("title") || textOf(element);
  const ids = root.getAttribute("aria-labelledby");
  const explicit = (ids ? ids.split(/\s+/).map((id) => labelText(document.getElementById(id))).join(" ") : "")
    || root.getAttribute("aria-label") || Array.from((root as HTMLInputElement).labels || []).map(labelText).join(" ");
  if (explicit) return squeeze(explicit).slice(0, 4000);
  const item = root.closest(".atsx-form-item, .ud-formily-item, .ud-form-item, .ant-form-item, fieldset, [role='group'], [role='radiogroup']");
  const label = item?.querySelector("legend, label, .ud-formily-item-label, .ud-form-item-label, .ant-form-item-label, .atsx-form-item-label");
  return squeeze(labelText(label || null) || root.getAttribute("title") || labelOf(root)).slice(0, 4000);
}
function optionLabel(element: Element): string {
  return squeeze(element.getAttribute("title") || element.querySelector("[title]")?.getAttribute("title")
    || element.querySelector(".ud__select__list__item__content")?.textContent || element.textContent || "");
}
function popupOptions(root: Element): HTMLElement[] {
  const popup = listboxOf(root);
  return popup ? Array.from(popup.querySelectorAll<HTMLElement>(OPTION_SELECTOR)).filter((e) => shown(e)
    && e.getAttribute("aria-disabled") !== "true" && !e.classList.contains("ud-select-item-option-disabled")
    && !e.classList.contains("ud__select__list__item--disabled")
    && !e.classList.contains("ud__select-item-option-disabled") && !e.classList.contains("ud__select-dropdown-menu-item-disabled")
    && !e.querySelector(OPTION_SELECTOR)) : [];
}
function selections(target: Target): string[] {
  if (target.kind === "select") return Array.from((target.root as HTMLSelectElement).selectedOptions)
    .filter((o) => o.value && !o.disabled && !/^select|^choose|^-+$|^please /i.test(o.text.trim())).map((o) => o.text.trim());
  if (target.kind === "group") return (target.controls as HTMLInputElement[]).filter((c) => c.checked).map((c) => fullLabel(c));
  const root = target.root;
  const items = root.querySelectorAll(".ud__select-selection-item, .ud__select-selection-selected-value, .ud-select-selection-item, .ant-select-selection-item, .atsx-select-selection-selected-value");
  if (items.length) return Array.from(items).map(optionLabel).filter(Boolean);
  const text = comboText(root);
  return text && !/^please (choose|select)|^select|^choose$/i.test(text) ? [text] : [];
}
function options(target: Target): string[] {
  if (target.kind === "select") return Array.from((target.root as HTMLSelectElement).options)
    .filter((o) => o.value && !o.disabled).map((o) => o.text.trim());
  if (target.kind === "group") return target.controls.map((c) => fullLabel(c));
  return popupOptions(target.root).map(optionLabel);
}
function usable(element: HTMLElement): boolean {
  return element.isConnected && !element.closest(".resumeEditForm-item, .ud__select-disabled, .ud-select-disabled, .ant-select-disabled, [hidden], [inert], [aria-disabled='true'], [aria-hidden='true']")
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
    const multi = target.kind === "select" ? (root as HTMLSelectElement).multiple
      : target.kind === "group" ? (target.controls[0] as HTMLInputElement).type === "checkbox"
      : root.getAttribute("aria-multiselectable") === "true" || !!root.querySelector("[aria-multiselectable='true']")
        || /(?:ud__|ud-|ant-|atsx-)select-(?:multiple|selection--multiple)/.test(root.className)
        || root.classList.contains("multiSelect") || !!root.querySelector(".multiSelect");
    const group = target.kind === "group" ? root.closest("fieldset, [role='radiogroup'], [role='group']") as HTMLElement | null : null;
    return { ref, question: fullLabel(group || root), section: sectionOf(root), multi, current: selections(target), options: options(target) };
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
      const form = input.closest("fieldset, [role='group'], [role='radiogroup'], form") || document.body;
      const groupKey = `${this.ref(form)}:${input.name || input.id}`;
      groups.set(groupKey, [...(groups.get(groupKey) || []), input]);
    }
    const add = (target: Target) => {
      if (!usable(target.root) || resolved.has(target.root) || target.controls.some((c) => resolved.has(c))) return;
      const ref = this.ref(target.root);
      const question = this.describe(ref, target);
      if (!question.question || (target.kind !== "combo" && !question.options.length)) return;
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
    return result.slice(0, 60);
  }
  async readOptions(ref: string): Promise<Question | null> {
    const target = this.targets.get(ref);
    if (!target || !usable(target.root) || this.blocked) return null;
    const epoch = this.epoch, url = location.href, before = selections(target);
    try {
      if (target.kind === "combo") {
        if (!(await closePopups())) { this.blocked = true; return null; }
        if (epoch !== this.epoch || url !== location.href) return null;
        press(comboTrigger(target.root));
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
  async choose(expected: Question, answer: string[], page: PageContext, confirmed = false): Promise<ChoiceResult> {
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
      && this.describe(expected.ref, target).question === expected.question
      && this.describe(expected.ref, target).section === expected.section
      && this.describe(expected.ref, target).multi === expected.multi
      && same(selections(target), expectedCurrent);
    if (!guard() || !same(initial, expected.current)) return fail("stale");
    if (!answer.length || new Set(answer).size !== answer.length || (!expected.multi && answer.length !== 1)
        || answer.some((a) => !expected.options.includes(a))) return fail("no_matching_option");
    if (initial.length && !owned(target.root, initial) && !confirmed) return fail("user_value");
    if (same(initial, answer)) return { ok: true, reason: "verified" };
    try {
      if (!(await closePopups()) || !guard()) return fail("stale");
      if (target.kind === "combo") {
        press(comboTrigger(target.root));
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
          const chosen = answer.includes(fullLabel(control));
          if (control.checked !== chosen) {
            const label = fullLabel(control);
            const next = expected.multi ? (chosen ? [...expectedCurrent, label] : expectedCurrent.filter((a) => a !== label)) : [label];
            control.click();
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
            press(comboTrigger(target.root));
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
  const excluded = Array.from(document.querySelectorAll(COMBOS));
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
