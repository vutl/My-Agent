// Unit boundary for UD's exact trigger/dropdown contract; the fixture suite checks DOM interaction.
import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({ entryPoints: ["src/form/widgets.ts"], bundle: true, format: "esm", write: false });
const { comboTrigger, comboSelections, comboHasUncommittedInput, listboxOf, closePopups, openCombo } = await import(
  `data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);
const original = Object.fromEntries(["document", "getComputedStyle", "KeyboardEvent", "MouseEvent", "PointerEvent", "HTMLInputElement", "window", "CSS"].map((key) => [key, globalThis[key]]));
let root, trigger, input, popup, events;

beforeEach(() => {
  events = [];
  const node = (className, role = "") => ({ className, classList: className.split(" "), role, hidden: false,
    parentElement: null, querySelector: () => null, querySelectorAll: () => [],
    getAttribute: () => null,
    getBoundingClientRect() { return { width: this.hidden ? 0 : 100, height: this.hidden ? 0 : 24 }; },
  });
  trigger = node("ud__select__selector");
  input = node("ud__select__selector__search__input", "combobox");
  popup = node("ud__select__dropdown");
  const matches = (element, selector) => selector.split(",").some((s) => s.trim() === `.${element.className}`
    || (s.trim() === "[role='combobox']" && element.role === "combobox"));
  root = { className: "ud__select", classList: ["ud__select"], parentElement: null, closest: () => root, getAttribute: () => null,
    querySelectorAll: () => [],
    cloneNode: () => ({ textContent: "", querySelectorAll: () => [] }),
    querySelector: (selector) => [trigger, input].find((element) => matches(element, selector)) || null };
  trigger.dispatchEvent = () => {}; trigger.click = () => { popup.hidden = false; };
  globalThis.window = {};
  globalThis.HTMLInputElement = class {};
  globalThis.MouseEvent = globalThis.PointerEvent = class {};
  globalThis.document = {
    addEventListener() {}, removeEventListener() {},
    getElementById: () => null,
    querySelectorAll: (selector) => matches(popup, selector) ? [popup] : [],
    activeElement: { ...node(""), closest: () => null,
      dispatchEvent(event) { events.push(event.key); if (event.key === "Escape") popup.hidden = true; },
      blur() {},
    },
  };
  globalThis.getComputedStyle = () => ({ visibility: "visible" });
  globalThis.KeyboardEvent = class { constructor(type, init) { Object.assign(this, init); } };
});
afterEach(() => {
  for (const [key, value] of Object.entries(original)) {
    if (value === undefined) delete globalThis[key];
    else globalThis[key] = value;
  }
});

test("UD opens through the selector instead of its readonly combobox input", () => {
  assert.equal(comboTrigger(root), trigger);
});

test("UD discovers only its newly visible dropdown without ARIA linking and closes it with Escape", async () => {
  assert.equal(listboxOf(root), null, "an unrelated visible dropdown is not ours");
  popup.hidden = true;
  openCombo(root);
  assert.equal(listboxOf(root), popup);
  assert.equal(await closePopups(), true);
  assert.deepEqual(events, ["Escape"]);
  assert.equal(listboxOf(root), null);
});

test("plain input readback separates committed values from search and active-option focus", () => {
  const attrs = { "aria-expanded": "false", "aria-controls": "choices" };
  const control = Object.assign(new HTMLInputElement(), {
    classList: [], parentElement: null, value: "Existing choice",
    closest: () => null, querySelector: () => null, querySelectorAll: () => [],
    getAttribute: (name) => attrs[name] || null,
  });
  document.getElementById = (id) => id === "choices" ? popup : null;
  assert.deepEqual(comboSelections(control), ["Existing choice"]);
  attrs["aria-expanded"] = "true";
  assert.deepEqual(comboSelections(control), ["Existing choice"], "opening preserves a populated input");
  control.value = "Search";
  attrs["aria-activedescendant"] = "focused-option";
  assert.deepEqual(comboSelections(control), [], "active option alone is not a selection");
  assert.equal(comboHasUncommittedInput(control), true, "search text remains protected user input");
  popup.querySelectorAll = () => [{ textContent: "Search" }];
  assert.deepEqual(comboSelections(control), ["Search"], "an explicitly selected option proves commitment");
  assert.equal(comboHasUncommittedInput(control), false);
  attrs["aria-expanded"] = "false";
  control.value = "Choose";
  assert.deepEqual(comboSelections(control), ["Choose"], "input values never become placeholders");
});

test("react-select preserves a hidden commitment during search and forgets a cleared value", () => {
  globalThis.CSS = { escape: (text) => text };
  input.value = "";
  let displays = [];
  root.className = "react-select__control css-control";
  root.classList = root.className.split(" ");
  root.querySelector = (selector) => selector === "input[role='combobox']" ? input : null;
  root.querySelectorAll = (selector) => selector === "input:not([type='hidden'])" ? [input] : displays;
  assert.deepEqual(comboSelections(root), []);
  input.value = "Pl";
  assert.deepEqual(comboSelections(root), [], "search before any selection is not a commitment");
  input.value = "";
  displays = [{ getAttribute: () => null, textContent: "Plus" }];
  assert.deepEqual(comboSelections(root), ["Plus"]);
  displays = [];
  for (const search of ["Pr", "Plus"]) {
    input.value = search;
    assert.deepEqual(comboSelections(root), ["Plus"], "typing hides the single-value node without clearing the selection");
    assert.equal(comboHasUncommittedInput(root), true, "every nonempty react-select search remains user-owned");
  }
  input.value = "";
  assert.deepEqual(comboSelections(root), [], "no display and no search proves the value was cleared");
  input.value = "Pr";
  assert.deepEqual(comboSelections(root), [], "later searches cannot revive a cleared commitment");
});
