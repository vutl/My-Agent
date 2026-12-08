// Check the content script's fetch/response contract without a server or browser.
import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { build } from "esbuild";

const { outputFiles } = await build({ entryPoints: ["src/form/questions.ts"], bundle: true, format: "esm", write: false });
const { jobContext } = await import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);
const original = Object.fromEntries(["location", "document", "NodeFilter", "fetch"].map((key) => [key, globalThis[key]]));

beforeEach(() => {
  globalThis.location = new URL("https://careers.example/resume/1234567890123456789/apply");
  globalThis.NodeFilter = { SHOW_TEXT: 4 };
  globalThis.document = {
    title: "Apply", body: {}, querySelector: () => null, querySelectorAll: () => [],
    createTreeWalker: () => ({ nextNode: () => null }),
  };
});
afterEach(() => {
  for (const [key, value] of Object.entries(original)) {
    if (value === undefined) delete globalThis[key];
    else globalThis[key] = value;
  }
});

test("application route fetches same-origin job_post_detail with credentials and preserves numeric IDs", async () => {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push([url, init]);
    return { ok: true, json: async () => ({ data: { job_post_detail: {
      title: "Research Engineer", city_info: { en_name: "Ho Chi Minh City" },
    } } }) };
  };
  const result = await jobContext();
  assert.deepEqual(calls, [["https://careers.example/api/v1/job/posts/1234567890123456789?portal_type=6&with_recommend=false", { credentials: "same-origin" }]]);
  assert.equal(result.job.posting_id, "1234567890123456789");
  assert.equal(result.job.title, "Research Engineer");
  assert.equal(result.job.city, "Ho Chi Minh City");
  assert.equal(result.job.country, "");
  globalThis.location = new URL("https://careers.example/resume/9876543210987654321/apply");
  assert.equal((await jobContext()).job.posting_id, "9876543210987654321");
});

test("failed job requests retain route identity and page-title fallback", async () => {
  for (const failure of [() => { throw new Error("offline"); }, () => ({ ok: false }),
    () => ({ ok: true, json: async () => { throw new Error("bad json"); } })]) {
    globalThis.fetch = async () => failure();
    const result = await jobContext();
    assert.equal(result.job.title, "Apply");
    assert.equal(result.job.posting_id, "1234567890123456789");
    assert.equal(result.job.city, undefined);
  }
});

test("an ordinary fallback page does not invent an endpoint or posting ID", async () => {
  globalThis.location = new URL("https://jobs.example/jobs/123/apply");
  globalThis.fetch = async () => { assert.fail("fallback pages have no implied API contract"); };
  const result = await jobContext();
  assert.equal(result.job.title, "Apply");
  assert.equal(result.job.posting_id, "");
});

test("cross-origin endpoints and navigation during a job fetch are rejected", async () => {
  globalThis.fetch = async () => {
    globalThis.location = new URL("https://careers.example/resume/other/apply");
    return { ok: false };
  };
  await assert.rejects(jobContext("https://other.example/job"), /same origin/);
  await assert.rejects(jobContext(), /context changed/);
});
