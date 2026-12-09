import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({ entryPoints: ["src/form/act.ts"], bundle: true, format: "esm", write: false });
const { matchOption } = await import(
  `data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);

const cases = JSON.parse(readFileSync(new URL("../fixtures/option-match-cases.json", import.meta.url), "utf8"));
test("matches the shared backend and browser option cases", () => {
  for (const { options, wanted, expect } of cases) {
    const index = matchOption(options.map((label, i) => ({ label, value: String(i) })), wanted);
    assert.equal(options[index] ?? null, expect, JSON.stringify({ options, wanted }));
  }
});

test("matches native option values and country aliases only when unambiguous", () => {
  const options = [{ label: "Korea, Republic of", value: "KR" }, { label: "Viet Nam", value: "VN" }];
  assert.equal(matchOption(options, "South Korea"), 0);
  assert.equal(matchOption(options, "vn"), 1);
  assert.equal(matchOption([...options, { label: "대한민국", value: "KOR" }], "South Korea"), -1);
  assert.equal(matchOption([...options, { label: "Vietnam", value: "VN" }], "vn"), -1);
});
