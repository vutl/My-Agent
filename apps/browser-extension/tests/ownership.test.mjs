// Ownership invariants can run without Chromium; widget interaction is covered by the fixture suite.
import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({ entryPoints: ["src/form/ownership.ts"], bundle: true, format: "esm", write: false });
const { remember, writable, owned, writableDate, rememberDate } = await import(
  `data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);

test("post-fill user edits revoke authority while untouched last writes remain writable", () => {
  const control = { isConnected: true };
  assert.equal(writable(control, ""), true);
  remember(control, "Professional working");
  assert.equal(writable(control, "Professional working"), true);
  assert.equal(writable(control, "Full professional"), false);
  assert.equal(writable(control, ["Professional working", "Extra"]), false);
});

test("ownership cannot move to replacement or detached controls or arise from equivalent content", () => {
  const original = { isConnected: true }, replacement = { isConnected: true };
  remember(original, "B2");
  assert.equal(writable(replacement, "B2"), false);
  assert.equal(owned(original, "Professional working"), false);
  original.isConnected = false;
  assert.equal(writable(original, "B2"), false);
});

test("a partial date write leaves a user's untouched endpoint protected on retry", () => {
  const range = { isConnected: true };
  rememberDate(range, 0, "2024-08");
  assert.equal(writableDate(range, 0, "2024-08"), true);
  assert.equal(writableDate(range, 1, "2026-09"), false);
  assert.equal(writableDate(range, 1, ""), true);
  rememberDate(range, 1, "2025-05");
  assert.equal(writableDate(range, 1, "2026-09"), false);
});
