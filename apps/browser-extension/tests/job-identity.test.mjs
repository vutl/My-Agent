// Pure helpers shared by the panel and the content script: job identity and the never-share filter.
import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";

async function load(entry) {
  const { outputFiles } = await build({ entryPoints: [entry], bundle: true, format: "esm", write: false });
  return import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);
}
const { sameJob } = await load("src/form/job.ts");
const { sensitiveText } = await load("src/form/sensitive.ts");

const base = { url: "https://jobs.example/apply", job: { posting_id: "p1", title: "Engineer", company: "Example Labs", text: "Apply 0/3000" } };
const withJob = (job, url = base.url) => ({ url, job: { ...base.job, ...job } });

test("sameJob ignores page text when the job has an identity, and checks every identity field", () => {
  assert.equal(sameJob(base, withJob({ text: "Apply 812/3000 Please enter a value" })), true);
  for (const key of ["posting_id", "title", "company", "country", "city", "location", "description"]) assert.equal(sameJob(base, withJob({ [key]: "Other" })), false, key);
  assert.equal(sameJob(base, withJob({}, base.url + "?job=2")), false);
  const titleOnly = { url: base.url, job: { title: "Engineer", text: "Role A details 0/3000" } };
  assert.equal(sameJob(titleOnly, { url: base.url, job: { title: "Engineer", text: "Role A details 45/3000" } }), true, "counters are masked");
  assert.equal(sameJob(titleOnly, { url: base.url, job: { title: "Engineer", text: "Role B details 0/3000" } }), false, "text is the identity here");
});

test("sensitiveText flags self-ID, authorization, sponsorship, pay and age wording in several languages", () => {
  for (const text of ["Gender", "What is your race?", "Disability status", "Are you a protected veteran?", "Will you now or in the future require sponsorship?",
    "Are you legally authorized to work in Canada?", "Expected salary", "$120k-$140k annual compensation", "Date of birth", "Giới tính", "Mức lương mong muốn", "성별", "희망 연봉"])
    assert.equal(sensitiveText(text), true, text);
  for (const text of ["Which plan are you on?", "Years of Python experience", "Do you own an account?", "Which tier next?", "Average latency"])
    assert.equal(sensitiveText(text), false, text);
});
