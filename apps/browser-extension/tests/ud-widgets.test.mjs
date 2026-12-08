// Unit boundary for UD's exact trigger/dropdown contract; the fixture suite checks DOM interaction.
import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({ entryPoints: ["src/form/widgets.ts"], bundle: true, format: "esm", write: false });
const { comboTrigger, listboxOf, closePopups } = await import(
  `data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);
const original = Object.fromEntries(["document", "getComputedStyle", "KeyboardEvent"].map((key) => [key, globalThis[key]]));
let root, trigger, input, popup, events;

beforeEach(() => {
  events = [];
  const node = (className, role = "") => ({ className, role, hidden: false,
    getAttribute: () => null,
    getBoundingClientRect() { return { width: this.hidden ? 0 : 100, height: this.hidden ? 0 : 24 }; },
  });
  trigger = node("ud__select__selector");
  input = node("ud__select__selector__search__input", "combobox");
  popup = node("ud__select__dropdown");
  const matches = (element, selector) => selector.split(",").some((s) => s.trim() === `.${element.className}`
    || (s.trim() === "[role='combobox']" && element.role === "combobox"));
  root = { closest: () => root, getAttribute: () => null,
    querySelector: (selector) => [trigger, input].find((element) => matches(element, selector)) || null };
  globalThis.document = {
    getElementById: () => null,
    querySelectorAll: (selector) => matches(popup, selector) ? [popup] : [],
    activeElement: {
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

test("UD discovers its visible dropdown without ARIA linking and closes it with Escape", async () => {
  assert.equal(listboxOf(root), popup);
  assert.equal(await closePopups(), true);
  assert.deepEqual(events, ["Escape"]);
  assert.equal(listboxOf(root), null);
});
