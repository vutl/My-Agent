/**
 * Repeatable sections (education, work, internships, projects, languages) and their reconciliation
 * with the profile.
 *
 * Desired state: the profile's entries. Actual state: the entries the page shows. The plan:
 * - fill an entry Aya added, or an entirely empty one (auto);
 * - fill the empty fields of an entry that already matches a profile entry (auto);
 * - change non-empty fields of a matching entry (needs the user's OK: the page or the user wrote them);
 * - add entries that are missing (auto);
 * - an entry with no profile counterpart is reported; removing it needs the user's OK.
 * Values the user typed are never changed without that OK. Nothing here submits a form.
 */

import { encode, remember, rememberDate, writable, writableDate } from "./ownership";
import { norm } from "./resolve";
import { chooseCombo, closePopups, comboText, fillMonthRange, fillText, monthRangeText, Outcome, press, sleep, waitFor } from "./widgets";

export type SectionKind = "education" | "work" | "internship" | "project" | "language";
export interface DesiredEntry { id: string; [key: string]: string | string[]; }
export type Desired = Record<SectionKind, DesiredEntry[]>;

type ControlKind = "text" | "combo" | "months";
interface Control {
  name: string;
  kind: ControlKind;
  element: Element;
}

export interface EntryView {
  index: number;
  values: Record<string, string>;
  empty: boolean;
}

export interface PlanItem {
  id: string;
  section: SectionKind;
  title: string;
  action: "add" | "fill" | "update" | "extra" | "ok";
  auto: boolean;
  label: string;
  changes: { field: string; from: string; to: string }[];
}

export interface Plan {
  adapter: string | null;
  sections: { kind: SectionKind; title: string; page: number; profile: number }[];
  items: PlanItem[];
}

export interface ItemResult {
  id: string;
  outcome: "done" | "partial" | "failed" | "skipped";
  fields: { field: string; ok: boolean; reason?: string }[];
}

// ---------- adapter: TikTok Careers (atsx design system) ----------

const KIND_BY_TITLE: [SectionKind, RegExp][] = [
  ["internship", /internship/i],
  ["work", /work experience|employment|kinh nghiem lam viec|경력/i],
  ["education", /education|hoc van|학력/i],
  ["project", /project/i],
  ["language", /language/i],
];

const FIELD_BY_LABEL: [string, RegExp][] = [
  ["company", /^(company|employer)( name)?$/],
  ["title", /^(job |project )?title$|^position$|^(project )?role$/],
  ["url", /^(project )?(url|link|website)$/],
  ["dates", /start.*end|^period$|^duration$/],
  ["description", /^description$|^responsibilities$/],
  ["school", /^school( name)?$|^university$|^institution$/],
  ["degree", /^degree$/],
  ["field", /field of study|^major$|^discipline$/],
  ["name", /^project( name)?$|^name$/],
  ["language", /^language$/],
  ["proficiency", /proficiency|^level$/],
];

/** Which profile field identifies an entry, per section. */
const KEY_FIELD: Record<SectionKind, string> = {
  education: "school", work: "company", internship: "company", project: "name", language: "language",
};

class AtsxSection {
  constructor(readonly kind: SectionKind, readonly title: string, readonly root: Element) {}

  entries(): Element[] {
    return Array.from(this.root.querySelectorAll(".resumeEditForm-item"));
  }

  controls(entry: Element): Control[] {
    const out: Control[] = [];
    for (const item of Array.from(entry.querySelectorAll(".atsx-form-item"))) {
      const label = norm(item.querySelector("label")?.textContent || "");
      const name = FIELD_BY_LABEL.find(([, pattern]) => pattern.test(label))?.[0];
      if (!name) continue;
      const months = item.querySelector(".atsx-date-picker-period-month");
      const combo = item.querySelector("[role='combobox']");
      const text = item.querySelector("textarea, input:not([type='hidden']):not(.atsx-date-picker-period-hidden-input)");
      if (months) out.push({ name, kind: "months", element: months });
      else if (combo) out.push({ name, kind: "combo", element: combo });
      else if (text) out.push({ name, kind: "text", element: text });
    }
    return out;
  }

  read(entry: Element): Record<string, string> {
    const values: Record<string, string> = {};
    for (const control of this.controls(entry)) {
      if (control.kind === "months") {
        const [start, end] = monthRangeText(control.element);
        values.start = start;
        values.end = end;
      } else if (control.kind === "combo") values[control.name] = comboText(control.element);
      else values[control.name] = (control.element as HTMLInputElement).value.trim();
    }
    return values;
  }

  async add(guard: () => boolean): Promise<Element | null> {
    if (!(await closePopups()) || !guard()) return null;
    const before = this.entries().length;
    const buttons = Array.from(this.root.querySelectorAll(".addMore-add"));
    const button = buttons[buttons.length - 1];
    if (!button) return null;
    press(button);
    const grown = await waitFor(() => this.entries().length > before, 2000);
    if (!grown) return null;
    const list = this.entries();
    return list[list.length - 1];
  }

  async remove(entry: Element, guard: () => boolean): Promise<boolean> {
    if (!(await closePopups()) || !guard()) return false;
    const before = this.entries().length;
    const icon = entry.querySelector(".formOperate-remove");
    if (!icon) return false;
    press(icon);
    return !!(await waitFor(() => this.entries().length < before, 2000));
  }
}

function atsxSections(): AtsxSection[] {
  const sections: AtsxSection[] = [];
  for (const root of Array.from(document.querySelectorAll(".createFormSection-mutiple"))) {
    const title = (root.querySelector(".createFormSection-text")?.textContent || "").trim();
    const kind = KIND_BY_TITLE.find(([, pattern]) => pattern.test(title))?.[0];
    if (kind) sections.push(new AtsxSection(kind, title, root));
  }
  return sections;
}

export function detectAdapter(): string | null {
  return document.querySelector(".createFormSection-mutiple .addMore-add, .resumeEditForm-item") ? "atsx" : null;
}

// ---------- reconciliation ----------

const STOP = new Set(["university", "of", "and", "the", "college", "institute", "school", "lab", "company", "inc", "ltd",
  "co", "corp", "jsc", "group", "technology", "dai", "hoc", "truong"]);

function words(text: string): Set<string> {
  return new Set(norm(text).split(/[^a-z0-9가-힣]+/).filter((word) => word.length > 1 && !STOP.has(word)));
}

export function similar(a: string, b: string): boolean {
  const x = norm(a), y = norm(b);
  if (!x || !y) return false;
  if (x === y || (Math.min(x.length, y.length) >= 4 && (x.includes(y) || y.includes(x)))) return true;
  const wa = words(a), wb = words(b);
  if (!wa.size || !wb.size) return false;
  const shared = [...wa].filter((word) => wb.has(word)).length;
  return shared / Math.min(wa.size, wb.size) >= 0.5;
}

/** The value each control should get for a profile entry, plus the alternatives a picker may list. */
function wantedFor(kind: SectionKind, entry: DesiredEntry): Record<string, { value: string; candidates?: string[]; search?: string }> {
  const desired = Object.fromEntries(Object.entries(entry).filter(([, value]) => typeof value === "string")) as Record<string, string>;
  switch (kind) {
    case "education":
      return {
        school: { value: desired.school_query || desired.school, candidates: [desired.school_query, desired.school], search: desired.school_query },
        degree: { value: desired.degree_level, candidates: [desired.degree_level] },
        field: { value: desired.field },
        start: { value: desired.start }, end: { value: desired.end },
      };
    case "work":
    case "internship":
      return {
        company: { value: desired.company }, title: { value: desired.title },
        start: { value: desired.start }, end: { value: desired.end }, description: { value: desired.description },
      };
    case "project":
      return { name: { value: desired.name }, title: { value: desired.title }, start: { value: desired.start },
        end: { value: desired.end }, url: { value: desired.url }, description: { value: desired.description } };
    case "language":
      return { language: { value: desired.language, candidates: [desired.language] },
        proficiency: { value: (entry.proficiency_candidates as string[] | undefined)?.[0] || "",
          candidates: entry.proficiency_candidates as string[] | undefined } };
  }
}

function thisMonth(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
}

function same(field: string, page: string, want: string): boolean {
  if (!want) return true;
  // "Present" on a form without that option: a future end date (expected graduation) means the same.
  if (field === "end" && want === "present" && /^\d{4}-\d{2}$/.test(page) && page >= thisMonth()) return true;
  if (field === "description") return norm(page).replace(/[^a-z0-9]/g, "") === norm(want).replace(/[^a-z0-9]/g, "");
  const a = norm(page), b = norm(want);
  if (a === b) return true;
  // A picker may list the official spelling ("… (HUST)"): containing the profile's name counts as the same.
  return ["school", "degree", "language"].includes(field) && a.length >= 4 && b.length >= 4 && (a.includes(b) || b.includes(a));
}

/** Creation is structural bookkeeping; every write needs separate control authority. */
const ayaEntries = new WeakSet<Element>(); // structural creation only, never overwrite authority
interface Approval { element: Element; from: string; to: string; }
let displayed = new Map<string, Approval[]>();
function snapshot(control: Control): string | string[] {
  return control.kind === "months" ? monthRangeText(control.element) : control.kind === "combo"
    ? comboText(control.element) : (control.element as HTMLInputElement).value;
}
function equivalent(field: string, page: string, spec: { value: string; candidates?: string[] }): boolean {
  return (spec.candidates?.length ? spec.candidates : [spec.value]).filter(Boolean).some((candidate) => same(field, page, candidate));
}
let cancelled = false;
export function cancel(): void {
  cancelled = true;
}

function match(section: AtsxSection, desired: DesiredEntry[]) {
  const key = KEY_FIELD[section.kind];
  const entries = section.entries().map((element, index) => {
    const values = section.read(element);
    return { element, index, values, empty: Object.values(values).every((value) => !value) };
  });
  const pairs = new Map<number, number>();            // desired index -> entry index
  const used = new Set<number>();
  desired.forEach((want, d) => {
    const target = wantedFor(section.kind, want)[key]?.value || "";
    const hit = entries.find((entry) => !used.has(entry.index) && !entry.empty && similar(entry.values[key] || "", target));
    if (hit) {
      pairs.set(d, hit.index);
      used.add(hit.index);
    }
  });
  desired.forEach((_, d) => {                          // reuse entirely empty entries before adding new ones
    if (pairs.has(d)) return;
    const blank = entries.find((entry) => !used.has(entry.index) && entry.empty);
    if (blank) {
      pairs.set(d, blank.index);
      used.add(blank.index);
    }
  });
  return { entries, pairs, used };
}

export function plan(desired: Partial<Desired>, capture = true): Plan {
  const approvals = new Map<string, Approval[]>();
  const adapter = detectAdapter();
  const result: Plan = { adapter, sections: [], items: [] };
  if (!adapter) return result;
  for (const section of atsxSections()) {
    const wantList = desired[section.kind] || [];
    const { entries, pairs, used } = match(section, wantList);
    result.sections.push({ kind: section.kind, title: section.title, page: entries.length, profile: wantList.length });
    wantList.forEach((want, d) => {
      const id = `${section.kind}:${want.id || d}`;
      const label = wantedFor(section.kind, want)[KEY_FIELD[section.kind]]?.value || id;
      const index = pairs.get(d);
      if (index === undefined) {
        result.items.push({ id, section: section.kind, title: section.title, action: "add", auto: true, label, changes: [] });
        return;
      }
      const entry = entries[index];
      const wanted = wantedFor(section.kind, want);
      const changes = Object.entries(wanted)
        .filter(([field, spec]) => !!spec.value && !equivalent(field, entry.values[field] || "", spec))
        .map(([field, spec]) => ({ field, from: entry.values[field] || "", to: spec.value }));
      const controls = section.controls(entry.element);
      const blocked = changes.some((change) => {
        const control = controls.find((c) => c.name === change.field || (c.kind === "months" && ["start", "end"].includes(change.field)));
        return change.from && (!control || (control.kind === "months"
          ? !writableDate(control.element, change.field === "start" ? 0 : 1, change.from)
          : !writable(control.element, snapshot(control))));
      });
      approvals.set(id, controls.map((control) => ({ element: control.element, from: encode(snapshot(control)),
        to: JSON.stringify(wanted) })));
      const action = !changes.length ? "ok" : blocked ? "update" : "fill";
      result.items.push({ id, section: section.kind, title: section.title, action, auto: action !== "update", label, changes });
    });
    entries.forEach((entry) => {
      if (used.has(entry.index) || entry.empty) return;
      const label = entry.values[KEY_FIELD[section.kind]] || Object.values(entry.values).find(Boolean) || `entry ${entry.index + 1}`;
      approvals.set(`extra:${section.kind}:${entry.index}:${norm(label).slice(0, 40)}`, [{ element: entry.element, from: JSON.stringify(entry.values), to: "remove" }]);
      result.items.push({
        id: `extra:${section.kind}:${entry.index}:${norm(label).slice(0, 40)}`, section: section.kind, title: section.title,
        action: "extra", auto: false, label, changes: [],
      });
    });
  }
  if (capture) displayed = approvals;
  return result;
}

async function fillEntry(section: AtsxSection, entry: Element, want: DesiredEntry, approval: Approval[]) {
  const wanted = wantedFor(section.kind, want);
  const url = location.href;
  const fields: ItemResult["fields"] = [];
  for (const control of section.controls(entry)) {
    if (cancelled) break;
    const live = () => snapshot(control);
    const guard = () => !cancelled && location.href === url && entry.isConnected && section.controls(entry).some((c) => c.element === control.element)
      && (control.kind === "months" ? (live() as string[]).every((value, index) => {
        const field = index === 0 ? "start" : "end";
        return same(field, value, wanted[field]?.value || "") || writableDate(control.element, index, value)
          || approval.some((a) => a.element === control.element && a.to === JSON.stringify(wanted)
            && (JSON.parse(a.from) as string[])[index] === value);
      }) : (writable(control.element, live()) || approval.some((a) => a.element === control.element
        && a.from === encode(live()) && a.to === JSON.stringify(wanted))));
    let outcome: Outcome;
    if (control.kind === "months") {
      const start = wanted.start?.value || "", end = wanted.end?.value || "";
      if (!start && !end) continue;
      const current = section.read(entry);
      if (same("start", current.start || "", start) && same("end", current.end || "", end)) continue;
      if (!guard()) { fields.push({ field: "dates", ok: false, reason: "page_value" }); continue; }
      const before = live() as string[];
      outcome = await fillMonthRange(control.element, start, end, String(want.expected_end || ""), guard, () => {
        (live() as string[]).forEach((value, index) => {
          if (value !== before[index]) rememberDate(control.element, index, value);
        });
      });
      fields.push({ field: "dates", ok: outcome.ok, reason: outcome.ok ? undefined : outcome.reason });
    } else {
      const spec = wanted[control.name];
      if (!spec?.value || equivalent(control.name, section.read(entry)[control.name] || "", spec)) continue;
      if (!guard()) { fields.push({ field: control.name, ok: false, reason: "page_value" }); continue; }
      outcome = control.kind === "combo"
        ? await chooseCombo(control.element, spec.candidates || [spec.value], spec.search || "", guard)
        : await fillText(control.element as HTMLInputElement, spec.value, guard);
      if (outcome.ok && (cancelled || location.href !== url || !control.element.isConnected
          || !section.controls(entry).some((c) => c.element === control.element))) outcome = { ok: false, reason: "stale" };
      if (outcome.ok) remember(control.element, live());
      fields.push({ field: control.name, ok: outcome.ok, reason: outcome.ok ? undefined : outcome.reason });
    }
    if (!(await closePopups())) { fields.push({ field: "popup", ok: false, reason: "popup_open" }); break; }
    await sleep(40);
  }
  return fields;
}

/** Carry out plan items by id. `confirmed` ids may overwrite page values or remove entries. */
export async function apply(desired: Partial<Desired>, ids: string[], confirmed: string[],
                            progress: (done: number, total: number, label: string) => void): Promise<ItemResult[]> {
  cancelled = false;
  const results: ItemResult[] = [];
  const url = location.href;
  const approved = displayed;
  const todo = plan(desired, false).items.filter((item) => ids.includes(item.id));
  const removals = todo.filter((item) => item.action === "extra");
  const fills = todo.filter((item) => item.action !== "extra");
  let done = 0;
  for (const item of fills) {
    if (cancelled || location.href !== url) {
      results.push({ id: item.id, outcome: "skipped", fields: [] });
      continue;
    }
    progress(done, todo.length, item.label);
    const section = atsxSections().find((candidate) => candidate.kind === item.section)!;
    const wantList = desired[item.section] || [];
    const d = wantList.findIndex((want, index) => `${item.section}:${want.id || index}` === item.id);
    const { entries, pairs } = match(section, wantList);
    let entry: Element | null = pairs.has(d) ? entries[pairs.get(d)!].element : null;
    if (!entry) entry = await section.add(() => !cancelled && location.href === url && section.root.isConnected);
    if (cancelled || location.href !== url) {
      results.push({ id: item.id, outcome: "skipped", fields: [] });
      continue;
    }
    if (!entry) {
      results.push({ id: item.id, outcome: "failed", fields: [{ field: "entry", ok: false, reason: "add_failed" }] });
      continue;
    }
    if (item.action === "add") ayaEntries.add(entry);
    const fields = await fillEntry(section, entry, wantList[d], confirmed.includes(item.id) ? approved.get(item.id) || [] : []);
    const failed = fields.filter((field) => !field.ok).length;
    results.push({ id: item.id, outcome: !failed ? "done" : failed === fields.length ? "failed" : "partial", fields });
    done++;
  }
  // Removals last, highest index first, each one re-checked against a fresh plan.
  for (const item of removals.sort((a, b) => Number(b.id.split(":")[2]) - Number(a.id.split(":")[2]))) {
    if (cancelled || location.href !== url || !confirmed.includes(item.id)) {
      results.push({ id: item.id, outcome: "skipped", fields: [] });
      continue;
    }
    progress(done, todo.length, item.label);
    const fresh = plan(desired, false).items.find((candidate) => candidate.id === item.id);
    const section = atsxSections().find((candidate) => candidate.kind === item.section)!;
    const entry = fresh ? section.entries()[Number(item.id.split(":")[2])] : null;
    const removal = approved.get(item.id)?.[0];
    const guard = () => !cancelled && location.href === url && !!entry?.isConnected
      && removal?.element === entry && removal.from === JSON.stringify(section.read(entry));
    const ok = !!entry && guard() && (await section.remove(entry, guard));
    results.push({ id: item.id, outcome: ok ? "done" : "failed", fields: [{ field: "entry", ok, reason: ok ? undefined : "remove_failed" }] });
    done++;
  }
  progress(todo.length, todo.length, "");
  return results;
}
