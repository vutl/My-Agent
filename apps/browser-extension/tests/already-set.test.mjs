// Exercise the real actor/registry without Chromium. The equal-value path must never write or claim ownership.
import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({ stdin: { contents: 'export { Actor } from "./src/form/act"; export { Registry } from "./src/form/scan";', resolveDir: process.cwd() },
  bundle: true, format: "esm", write: false });
const { Actor, Registry } = await import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);

class Input {
  type = "text"; isConnected = true; disabled = false; readOnly = false; parentElement = null; labels = [];
  validity = { valid: true }; writes = 0;
  constructor(value) { this.value = value; }
  getAttribute(name) { return name === "aria-label" ? "LinkedIn" : null; }
  closest() { return null; }
  getClientRects() { return [this.getBoundingClientRect()]; }
  getBoundingClientRect() { return { width: 100, height: 20, right: 100, bottom: 20 }; }
  focus() { this.writes++; throw new Error("must not write"); }
}

test("equal live values count as filled without events or ownership; different values stay protected", async () => {
  const globals = { HTMLInputElement: Input, HTMLSelectElement: class {}, HTMLTextAreaElement: class {},
    getComputedStyle: () => ({ visibility: "visible", display: "block", opacity: "1" }), window: { scrollX: 0, scrollY: 0 } };
  const previous = Object.fromEntries(Object.keys(globals).map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  Object.assign(globalThis, globals);
  try {
    // Longer than the scan preview: the actor must compare the complete live value.
    const value = `https://linkedin.example/in/${"a".repeat(90)}`;
    const input = new Input(value), registry = new Registry(), actor = new Actor(registry);
    registry.targets.set("f1", [input]);
    const action = { ref: "f1", key: "linkedin", value };
    const equal = await actor.fill(action);
    assert.equal(equal.outcome, "filled"); assert.equal(equal.reason, "already_set");
    assert.equal(registry.owner(input), "user"); assert.equal(registry.written.has(input), false);
    assert.equal((await actor.fill({ ...action, value: value + "different" })).reason, "user_value");
    input.value = value + "user edit";
    assert.equal((await actor.fill(action)).reason, "user_value");
    assert.equal(input.value, value + "user edit"); assert.equal(input.writes, 0);
    input.isConnected = false;
    assert.equal((await actor.fill(action)).reason, "stale_ref");
  } finally {
    for (const [key, descriptor] of Object.entries(previous)) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor); else delete globalThis[key];
    }
  }
});
