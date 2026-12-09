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

export const COMBOS = ".ud__select, .ud-select, .ant-select, .atsx-select, [role='combobox'], button[aria-haspopup='listbox']";
const SELECTIONS = ".atsx-select-selection-selected-value, .ant-select-selection-item, .ud__select-selection-item, .ud__select-selection-selected-value, .ud-select-selection-item";
const OPTION_SELECTOR = "[role='option'], .ud__select__list__item, .ud__select-item-option, .ud__select-dropdown-menu-item, .ud-select-item-option, .ant-select-item-option, .atsx-select-dropdown-menu-item";
const multiple = new WeakMap<Element, boolean>();
const openedFrom = new Map<Element, Set<Element>>();
const inputCommitments = new WeakMap<HTMLInputElement, string>();
const reactCommitments = new WeakMap<Element, string[]>();
const classTokens = (node: Element) => Array.from(node.classList);
const reactControl = (node: Element) => classTokens(node).some((c) => c.endsWith("__control") || /^css-.+-control$/.test(c))
  && !!node.querySelector("input[role='combobox']");

/** Shared widget ownership for interaction, readback and job-text exclusions. */
export function comboFamily(combo: Element) {
  let root = combo.closest(".ud__select, .ud-select, .ant-select, .atsx-select") || combo;
  for (let node: Element | null = combo; node && node !== document.body; node = node.parentElement) {
    if (reactControl(node)) { root = node; break; }
  }
  const react = reactControl(root);
  const prefix = classTokens(root).find((c) => c.endsWith("__control"))?.slice(0, -"__control".length);
  const part = (name: string) => prefix ? `.${CSS.escape(prefix + "__" + name)}` : `[class*='css-'][class$='-${name}']`;
  const searches = [...(root instanceof HTMLInputElement ? [root] : []), ...root.querySelectorAll<HTMLInputElement>("input:not([type='hidden'])")];
  const trigger = react ? root : root.querySelector("[role='combobox'], button[aria-haspopup], .ud__select__selector, .ud__select-selector, .ud__select-selection, .ud-select-selector, .ant-select-selector") || root;
  const displays = Array.from(root.querySelectorAll(react ? `${part("single-value")}, ${part("multi-value__label")}, [class$='-multiValue'] > :first-child` : SELECTIONS));
  // CSS-only react-select uses emotion's camelCase suffixes for value components.
  if (react && !prefix) {
    for (const node of root.querySelectorAll("[class]")) {
      if (classTokens(node).some((c) => /^css-.+-(singleValue|multiValueLabel)$/.test(c))) displays.push(node);
    }
  }
  const references = new Set<Element>();
  const announcements = new Set<Element>();
  for (const node of new Set([root, trigger, ...searches])) {
    for (const attr of ["aria-controls", "aria-owns", "aria-describedby"]) {
      for (const id of (node.getAttribute(attr) || "").split(/\s+/).filter(Boolean)) {
        const found = document.getElementById(id);
        if (!found) continue;
        if (attr !== "aria-describedby") references.add(found);
        else if (!found.matches("label, legend") && (found.matches("[aria-live], [role='log']") || /(?:live-region|aria-selection)$/.test(id))) announcements.add(found);
      }
    }
  }
  if (react && root.parentElement) {
    // React-select's initial-focus span and live region are siblings of the control, not children.
    // Stay within the owning container and never absorb a neighboring widget or question label.
    const owner = root.parentElement;
    if (owner.querySelectorAll("input[role='combobox']").length === 1) {
      owner.querySelectorAll("[aria-live], [role='log'], [id$='-live-region']").forEach((node) => announcements.add(node));
    }
  }
  return { root, trigger, searches, displays: [...new Set(displays)], references, announcements, react,
    menuSelector: react ? prefix ? `.${CSS.escape(prefix + "__menu")}` : "[class*='css-'][class$='-menu']" : "",
    optionSelector: prefix ? `${OPTION_SELECTOR}, .${CSS.escape(prefix + "__option")}` : OPTION_SELECTOR };
}

export function comboRoot(combo: Element): Element { return comboFamily(combo).root; }
export function comboTrigger(combo: Element): Element { return comboFamily(combo).trigger; }
/** Nonempty search text is not a selection, but still belongs to the user. */
export function comboHasUncommittedInput(combo: Element): boolean {
  const selected = comboSelections(combo);
  const family = comboFamily(combo);
  return family.searches.some((input) => !!input.value && (family.react || !selected.includes(input.value)));
}
export function comboSelections(combo: Element): string[] {
  const family = comboFamily(combo);
  if (family.react) {
    const displayed = family.displays.map((e) => e.getAttribute("title") || e.textContent?.trim() || "").filter(Boolean);
    // React-select temporarily unmounts a single value while the user types. Keep only a
    // previously observed commitment during that search; focused options prove nothing.
    if (displayed.length || !family.searches.some((input) => !!input.value)) {
      reactCommitments.set(family.root, displayed);
      return displayed;
    }
    return reactCommitments.get(family.root) || [];
  }
  if (family.displays.length) return family.displays.map((e) => e.getAttribute("title") || e.textContent?.trim() || "").filter(Boolean);
  if (family.root instanceof HTMLInputElement) {
    const input = family.root, value = input.value;
    if (input.getAttribute("aria-expanded") !== "true") {
      inputCommitments.set(input, value);
      return value ? [value] : [];
    }
    // Opening a populated control must not erase its committed readback. While searching,
    // focus (aria-activedescendant) alone says nothing about which option was selected.
    const selected = [...family.references].flatMap((popup) => Array.from(popup.querySelectorAll("[role='option'][aria-selected='true']")));
    return value && (inputCommitments.get(input) === value || selected.some((option) => option.textContent?.trim() === value)) ? [value] : [];
  }
  const clone = family.root.cloneNode(true) as Element;
  clone.querySelectorAll("[class*='placeholder'], input, [class*='mirror'], [aria-live], [role='log']").forEach((node) => node.remove());
  const text = (clone.textContent || "").replace(/\s+/g, " ").trim();
  return text ? [text] : [];
}
export function comboText(combo: Element): string { return comboSelections(combo).join(", "); }
export function comboMultiple(combo: Element): boolean {
  const family = comboFamily(combo), popup = listboxOf(combo);
  const multi = family.root.getAttribute("aria-multiselectable") === "true"
    || !!family.root.querySelector("[aria-multiselectable='true'], .multiSelect") || family.root.classList.contains("multiSelect")
    || /(?:ud__|ud-|ant-|atsx-)select-(?:multiple|selection--multiple)/.test(family.root.className)
    || Array.from(family.root.querySelectorAll("[class]")).some((node) => classTokens(node).some((c) => /__value-container--is-multi$|__multi-value$|-multiValue$/.test(c)))
    || popup?.getAttribute("aria-multiselectable") === "true";
  if (multi) multiple.set(family.root, true);
  return multi || multiple.get(family.root) === true;
}

export function listboxOf(combo: Element): Element | null {
  const family = comboFamily(combo);
  const linked = [...family.references].filter(shown);
  if (linked.length) return linked.length === 1 ? linked[0] : null;
  const before = openedFrom.get(family.root);
  if (!before) return null;
  const open = openPopups().filter((e) => !before?.has(e));
  return open.length === 1 ? open[0] : null;
}
export function openCombo(combo: Element): void {
  const family = comboFamily(combo);
  comboSelections(combo); // remember an input's collapsed value before it becomes a search box
  openedFrom.set(family.root, new Set(openPopups()));
  press(family.trigger);
}
export function comboOptions(combo: Element): HTMLElement[] {
  const family = comboFamily(combo), popup = listboxOf(combo);
  return popup ? Array.from(popup.querySelectorAll<HTMLElement>(family.optionSelector)).filter((e) => shown(e)
    && e.getAttribute("aria-disabled") !== "true" && !/(?:^| )\S*(?:-disabled|--disabled)(?: |$)/.test(e.className)
    && !e.querySelector(family.optionSelector)) : [];
}
export function widgetContextExclusions(): Element[] {
  const excluded = new Set<Element>();
  for (const combo of document.querySelectorAll(COMBOS)) {
    const family = comboFamily(combo);
    excluded.add(family.root);
    family.announcements.forEach((node) => excluded.add(node));
    family.references.forEach((node) => excluded.add(node));
  }
  popupCandidates().forEach((node) => excluded.add(node));
  return [...excluded];
}

/** Label resolution shares the same bounded announcement ownership as context extraction. */
export function widgetAnnouncementNodes(): Element[] {
  return [...new Set(Array.from(document.querySelectorAll(COMBOS)).flatMap((combo) => [...comboFamily(combo).announcements]))];
}

function closeCombo(combo: Element): void {
  const family = comboFamily(combo);
  if (!family.react || family.searches.some((input) => input.getAttribute("aria-expanded") === "true")) {
    (family.searches[0] || family.root).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  }
  (document.activeElement as HTMLElement | null)?.blur();
}

/**
 * ARIA combobox (antd/atsx, many design systems): open it, optionally type a search, pick the option
 * that matches one of the candidates, check the selection shows it.
 */
export async function chooseCombo(combo: Element, candidates: string[], search = "", guard: Guard = () => true): Promise<Outcome> {
  if (!guard()) return { ok: false, reason: "stale" };
  if (comboHasUncommittedInput(combo)) return { ok: false, reason: "user_value" };
  if (!guard() || !(await closePopups())) return { ok: false, reason: "stale" };
  combo = comboRoot(combo);
  try {
    const wanted = candidates.filter(Boolean);
    if (!wanted.length) return { ok: false, reason: "no_value" };
    if (wanted.some((name) => norm(comboText(combo)) === norm(name))) return { ok: true };
    if (!guard()) return { ok: false, reason: "stale" };
    openCombo(combo);
    let listbox = await waitFor(() => listboxOf(combo), 1500);
    const input = comboFamily(combo).searches[0];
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
    const options = comboOptions(combo);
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
function popupCandidates(): Element[] {
  const found = new Set<Element>(document.querySelectorAll(POPUPS));
  for (const combo of document.querySelectorAll(COMBOS)) {
    const family = comboFamily(combo);
    if (family.menuSelector) document.querySelectorAll(family.menuSelector).forEach((node) => found.add(node));
  }
  // A menu wrapper and its nested listbox are one popup, not ambiguous owners.
  return [...found].filter((node) => ![...found].some((parent) => parent !== node && parent.contains(node)));
}
const openPopups = () => popupCandidates().filter(shown);

/**
 * Close any dropdown or picker left open (Escape, then a click on an empty spot of the page, which is
 * how these widgets dismiss). Called after a handler fails and before adding or removing entries:
 * an open picker swallows the next clicks and the whole run looks stuck.
 */
export async function closePopups(): Promise<boolean> {
  const closed = () => { openedFrom.clear(); return true; };
  if (!openPopups().length) return closed();
  // Escape only open families: a closed clearable react-select can erase its value on Escape.
  for (const combo of document.querySelectorAll(COMBOS)) {
    const family = comboFamily(combo);
    if (family.root.getAttribute("aria-expanded") === "true" || family.searches.some((input) => input.getAttribute("aria-expanded") === "true") || listboxOf(combo)) {
      const target = (family.searches[0] || family.trigger) as HTMLElement;
      target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true }));
      target.blur();
    }
  }
  if (!openPopups().length) return closed();
  let target = (document.activeElement as HTMLElement | null) || document.body;
  if (target !== document.body) {
    const family = comboFamily(target);
    if (family.react && !family.searches.some((input) => input.getAttribute("aria-expanded") === "true")) target = document.body;
  }
  target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true }));
  target.blur?.();
  if (await waitFor(() => !openPopups().length, 300)) return closed();
  press(document.body);
  return await waitFor(() => !openPopups().length, 800) ? closed() : false;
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
