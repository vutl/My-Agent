/**
 * Component handlers: how to put a value into one kind of control and check that the page took it.
 * Each returns an outcome; none throws on a page that behaves differently, and none submits anything.
 */

import { matchOption } from "./act";
import { norm } from "./resolve";

export type Guard = () => boolean;
export type Outcome = { ok: true } | { ok: false; reason: string };

export const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export async function waitFor<T>(probe: () => T | null | undefined | false, timeout = 2000, step = 50): Promise<T | null> {
  const end = Date.now() + timeout;
  for (;;) {
    const value = probe();
    if (value) return value;
    if (Date.now() > end) return null;
    await sleep(step);
  }
}

export function shown(element: Element | null | undefined): boolean {
  if (!element) return false;
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 && getComputedStyle(element).visibility !== "hidden";
}

/** A user-like click: pointer and mouse events, then click (some widgets listen to mousedown only). */
export function press(element: Element): void {
  // Some design-system triggers are <button> without type=button. Scope suppression to Aya's
  // synchronous click so a widget interaction cannot submit, while later user clicks still can.
  const preventSubmit = (event: Event) => { event.preventDefault(); event.stopImmediatePropagation(); };
  document.addEventListener("submit", preventSubmit, true);
  try {
    const init = { bubbles: true, cancelable: true, view: window };
    element.dispatchEvent(new PointerEvent("pointerdown", init));
    element.dispatchEvent(new MouseEvent("mousedown", init));
    element.dispatchEvent(new PointerEvent("pointerup", init));
    element.dispatchEvent(new MouseEvent("mouseup", init));
    (element as HTMLElement).click();
  } finally {
    document.removeEventListener("submit", preventSubmit, true);
  }
}

export function setNative(control: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  const proto = control instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(control, value);
  control.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText" }));
}

export async function fillText(control: HTMLInputElement | HTMLTextAreaElement, value: string, guard: Guard = () => true): Promise<Outcome> {
  if (!guard()) return { ok: false, reason: "stale" };
  control.focus();
  setNative(control, value);
  control.dispatchEvent(new Event("change", { bubbles: true }));
  control.blur();
  await sleep(30);
  return control.value === value ? { ok: true } : { ok: false, reason: "readback_mismatch" };
}

/** Visible text of a combobox's current selection (placeholder and the search box excluded). */
export function comboText(combo: Element): string {
  combo = comboRoot(combo);
  const selected = combo.querySelectorAll(".atsx-select-selection-selected-value, .ant-select-selection-item, .ud__select-selection-item, .ud__select-selection-selected-value, .ud-select-selection-item");
  if (selected.length) return Array.from(selected).map((e) => e.getAttribute("title") || e.textContent?.trim() || "").join(", ");
  const clone = combo.cloneNode(true) as Element;
  clone.querySelectorAll("[class*='placeholder'], input, [class*='mirror']").forEach((node) => node.remove());
  const text = (clone.textContent || "").replace(/\s+/g, " ").trim();
  if (text) return text;
  const search = combo.querySelector("input") as HTMLInputElement | null;
  return search?.value.trim() || "";
}

export function comboRoot(combo: Element): Element {
  return combo.closest(".ud__select, .ud-select, .ant-select, .atsx-select") || combo;
}
export function comboTrigger(combo: Element): Element {
  const root = comboRoot(combo);
  return root.querySelector(".ud__select__selector, .ud__select-selector, .ud__select-selection, .ud-select-selector, .ant-select-selector, [role='combobox']") || root;
}
export function listboxOf(combo: Element): Element | null {
  combo = comboRoot(combo);
  const id = combo.getAttribute("aria-controls") || combo.getAttribute("aria-owns")
    || combo.querySelector("[aria-controls]")?.getAttribute("aria-controls");
  const byId = id ? document.getElementById(id) : null;
  if (byId && shown(byId)) return byId;
  const open = Array.from(document.querySelectorAll("[role='listbox'], .ud__select__dropdown, .ud__select-dropdown, .ud-select-dropdown, .ant-select-dropdown, .atsx-select-dropdown")).filter(shown);
  return open[open.length - 1] || null;
}

function closeCombo(combo: Element): void {
  combo.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  (document.activeElement as HTMLElement | null)?.blur();
}

/**
 * ARIA combobox (antd/atsx, many design systems): open it, optionally type a search, pick the option
 * that matches one of the candidates, check the selection shows it.
 */
export async function chooseCombo(combo: Element, candidates: string[], search = "", guard: Guard = () => true): Promise<Outcome> {
  if (!guard() || !(await closePopups())) return { ok: false, reason: "stale" };
  combo = comboRoot(combo);
  try {
    const wanted = candidates.filter(Boolean);
    if (!wanted.length) return { ok: false, reason: "no_value" };
    if (wanted.some((name) => norm(comboText(combo)) === norm(name))) return { ok: true };
    if (!guard()) return { ok: false, reason: "stale" };
    press(comboTrigger(combo));
    let listbox = await waitFor(() => listboxOf(combo), 1500);
    const input = combo.querySelector("input") as HTMLInputElement | null;
    if (search && input) {
      // Site search is often a plain substring match: "Chung Ang University" misses "Chung-Ang University".
      // Try the full name, then its first two words, then the first word.
      const terms = search.split(/\s+/);
      const queries = [...new Set([search, terms.slice(0, 2).join(" "), terms[0]])].filter((query) => query.length >= 3);
      for (const query of queries) {
        if (!guard()) return { ok: false, reason: "stale" };
        input.focus();
        setNative(input, query);
        await sleep(150);
        const box = await waitFor(() => {
          const found = listboxOf(combo);
          return found && found.querySelector("[role='option']") ? found : null;
        }, 2500);
        const texts = box ? Array.from(box.querySelectorAll("[role='option']")).map((option) => ({ value: "", label: option.textContent?.trim() || "" })) : [];
        if (texts.length && wanted.some((name) => matchOption(texts, name) >= 0)) break;
      }
      listbox = listboxOf(combo);
    }
    if (!listbox) {
      closeCombo(combo);
      return { ok: false, reason: "no_listbox" };
    }
    const options = Array.from(listbox.querySelectorAll<HTMLElement>("[role='option']"))
      .filter((option) => option.getAttribute("aria-disabled") !== "true");
    const labels = options.map((option) => ({ value: option.getAttribute("data-value") || "", label: option.textContent?.trim() || "" }));
    let index = -1;
    for (const name of wanted) {
      index = matchOption(labels, name);
      if (index >= 0) break;
    }
    if (index < 0) {
      closeCombo(combo);
      return { ok: false, reason: "no_matching_option" };
    }
    const chosen = labels[index].label;
    if (!guard()) return { ok: false, reason: "stale" };
    press(options[index]);
    const done = await waitFor(() => norm(comboText(combo)) === norm(chosen), 1500);
    return done ? { ok: true } : { ok: false, reason: "readback_mismatch" };
  } finally {
    if (!(await closePopups())) return { ok: false, reason: "popup_open" };
  }
}

/** "YYYY-MM" / "present" / "YYYY" -> parts; null when the month is unknown (the user picks it). */
function parseMonth(value: string): { year: string; month: string } | "present" | null {
  if (value === "present") return "present";
  const match = /^(\d{4})-(\d{2})$/.exec(value);
  return match ? { year: match[1], month: match[2] } : null;
}

const openDropdown = () =>
  Array.from(document.querySelectorAll(".atsx-date-picker-dropdown")).find(shown) || null;

const POPUPS = ".atsx-date-picker-dropdown, .atsx-select-dropdown, .ant-select-dropdown, .ant-picker-dropdown, .ud__select__dropdown, .ud__select-dropdown, .ud-select-dropdown, [role='listbox']";
const openPopups = () => Array.from(document.querySelectorAll(POPUPS)).filter(shown);

/**
 * Close any dropdown or picker left open (Escape, then a click on an empty spot of the page, which is
 * how these widgets dismiss). Called after a handler fails and before adding or removing entries:
 * an open picker swallows the next clicks and the whole run looks stuck.
 */
export async function closePopups(): Promise<boolean> {
  if (!openPopups().length) return true;
  const target = (document.activeElement as HTMLElement | null) || document.body;
  target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true }));
  target.blur?.();
  if (await waitFor(() => !openPopups().length, 300)) return true;
  press(document.body);
  return !!(await waitFor(() => !openPopups().length, 800));
}

async function pickMonth(dropdown: Element, value: { year: string; month: string } | "present", guard: Guard): Promise<boolean> {
  if (!guard()) return false;
  const [years, months] = Array.from(dropdown.querySelectorAll(".atsx-date-picker-period-month-panel-list"));
  if (value === "present") {
    const present = dropdown.querySelector<HTMLElement>("[data-cy='-']");
    if (!present) return false;
    press(present);
    return true;
  }
  const year = years?.querySelector<HTMLElement>(`[data-cy='${value.year}']`);
  if (!year) return false;
  press(year);
  await sleep(80);
  const month = months?.querySelector<HTMLElement>(`[data-cy='${value.month}']`);
  if (!month) return false;
  if (!guard()) return false;
  press(month);
  return true;
}

export function monthRangeText(picker: Element): [string, string] {
  const parts = Array.from(picker.querySelectorAll(".atsx-date-picker-period-month-label")).map((part) =>
    (part.textContent || "").replace(/\s+/g, "").replace(/^YYYY-MM$/, ""));
  const fix = (text = "") => (/^present$/i.test(text) ? "present" : text);
  return [fix(parts[0]), fix(parts[1])];
}

/**
 * atsx month-range picker (TikTok Careers): start year+month, then end year+month or Present.
 * Some pickers have no Present (TikTok's education asks for the expected graduation date instead):
 * then `expectedEnd` is used when the profile has one; otherwise the start is kept, the picker is
 * closed and the result says the user must pick the end ("no_present_option"). No date is guessed.
 */
export async function fillMonthRange(picker: Element, start: string, end: string, expectedEnd = "", guard: Guard = () => true, written: () => void = () => {}): Promise<Outcome> {
  if (!guard() || !(await closePopups())) return { ok: false, reason: "stale" };
  try {
    const from = parseMonth(start);
    let to = parseMonth(end);
    if (!from || from === "present" || !to) return { ok: false, reason: "month_unknown" };
    const [currentStart, currentEnd] = monthRangeText(picker);
    if (currentStart === start && currentEnd === end) return { ok: true };
    const fail = async (reason: string): Promise<Outcome> => {
      await closePopups();
      return { ok: false, reason };
    };
    const parts = picker.querySelectorAll(".atsx-date-picker-period-month-label");
    if (currentStart !== start) {
      if (!guard()) return fail("stale");
      press(parts[0]);
      const dropdown = await waitFor(openDropdown, 1500);
      if (!dropdown || !(await pickMonth(dropdown, from, guard))) return fail("picker_option_missing");
      // Claim only the expected partial write; an intervening edit to the other endpoint is not ours.
      const partial = monthRangeText(picker);
      if (partial[0] !== start || partial[1] !== currentEnd) return fail("stale");
      written();
      await sleep(120);
    }
    if (!guard()) return fail("stale");
    if (monthRangeText(picker)[1] === end) return { ok: true };
    let dropdown = openDropdown();
    if (!dropdown) {
      if (!guard()) return fail("stale");
      press(parts[1]);
      dropdown = await waitFor(openDropdown, 1500);
    }
    if (!dropdown) return fail("picker_option_missing");
    let shownEnd = end;
    if (to === "present" && !dropdown.querySelector("[data-cy='-']")) {
      const expected = parseMonth(expectedEnd);
      if (!expected || expected === "present") return fail("no_present_option");
      to = expected;
      shownEnd = expectedEnd;
    }
    if (!(await pickMonth(dropdown, to, guard))) return fail("picker_option_missing");
    const actual = monthRangeText(picker);
    if (actual[0] !== start || actual[1] !== shownEnd) return fail("readback_mismatch");
    written();
    const done = await waitFor(() => {
      const [a, b] = monthRangeText(picker);
      return a === start && b === shownEnd;
    }, 1500);
    await closePopups();
    return done ? { ok: true } : { ok: false, reason: "readback_mismatch" };
  } finally {
    if (!(await closePopups())) return { ok: false, reason: "popup_open" };
  }
}
