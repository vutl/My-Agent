// The bridge's wire contract with Aya (plan §1), with a fake fetch: no server, no browser.
import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import { contractErrors } from "./helpers.mjs";

const { outputFiles } = await build({ entryPoints: ["src/bridge.ts"], bundle: true, format: "esm", write: false });
const { Bridge, BridgeError, backendSize, wireQuestion } = await import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].text).toString("base64")}`);

const context = { url: "https://jobs.example/apply", job: { title: "Engineer", company: "Example Labs", text: "Apply", description: "Build things." } };
const textarea = { ref: "q1", kind: "text", input: "textarea", question: "Why this team?", section: "", options: [], multi: false, current: [],
  placeholder: "A few sentences", helper: "Max 300 words", maxLength: 3000, required: true };
const choice = { ref: "q2", kind: "choice", question: "Plan?", section: "", options: ["Free", "Plus"], multi: false, current: [], helper: "Pick one" };
const plain = { ref: "q3", kind: "text", input: "text", question: "Headline", section: "", options: [], multi: false, current: [] };

/** A fake backend: `contract` decides which bodies it accepts; every request is recorded. */
function backend({ contract = "reasoning", status, detail } = {}) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    const path = new URL(url).pathname, body = JSON.parse(init.body);
    calls.push({ path, body });
    if (status) return { ok: false, status, json: async () => ({ detail: detail || [{ loc: ["body", "x"], msg: "broken" }] }) };
    const errors = contractErrors(contract, path, body);
    if (errors.length) return { ok: false, status: 422, json: async () => ({ detail: errors }) };
    return { ok: true, status: 200, json: async () => path.endsWith("/save") ? { saved: true, applicable: true } : { answers: [] } };
  };
  return calls;
}
const bridge = () => new Bridge({ backend: "http://aya.test", token: "t" });

test("wire questions: new keys only when set, text-only keys never on a choice, snake_case limits", () => {
  assert.deepEqual(wireQuestion(textarea), { ref: "q1", question: "Why this team?", section: "", options: [], multi: false, kind: "text",
    input: "textarea", placeholder: "A few sentences", helper: "Max 300 words", max_length: 3000, required: true });
  assert.deepEqual(wireQuestion({ ...choice, placeholder: "Select", maxLength: 20 }), { ref: "q2", question: "Plan?", section: "", options: ["Free", "Plus"],
    multi: false, kind: "choice", helper: "Pick one" });
  assert.deepEqual(Object.keys(wireQuestion(plain)).sort(), ["input", "kind", "multi", "options", "question", "ref", "section"]);
});

test("answers sends features and answered under the strict reasoning contract", async () => {
  const calls = backend();
  await bridge().answers(context, [textarea, choice, plain], [{ question: "Plan?", section: "", answer: ["Plus"] }]);
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].body.features, ["reasoning"]);
  assert.deepEqual(calls[0].body.answered, [{ question: "Plan?", section: "", answer: ["Plus"] }]);
  assert.equal(calls[0].body.job.description, "Build things.");
});

test("answered is capped to 60 items of 500 characters and trimmed oldest-first near the body budget", async () => {
  const calls = backend();
  const many = Array.from({ length: 80 }, (_, i) => ({ question: `Q${i} ${"x".repeat(900)}`, section: "", answer: ["y".repeat(900)] }));
  await bridge().answers(context, [plain], many);
  const sent = calls[0].body.answered;
  assert.equal(sent.length, 60);
  assert.ok(sent.every((item) => item.question.length <= 500 && item.answer[0].length <= 500));
  assert.match(sent.at(-1).question, /^Q79 /, "the newest answers are kept");
  const big = { ...context, job: { ...context.job, text: "t".repeat(2000), description: "d".repeat(4000) } };
  const huge = Array.from({ length: 60 }, (_, i) => ({ question: `Q${i} ${"x".repeat(600)}`, section: "s".repeat(500), answer: Array(100).fill("y".repeat(500)) }));
  await bridge().answers(big, [plain], huge);
  const trimmed = calls[1].body;
  assert.ok(JSON.stringify(trimmed).length <= 95000);
  assert.ok(trimmed.answered === undefined || trimmed.answered.at(-1).question.startsWith("Q59 "));
});

test("a 422 from an older backend is retried once in the old shape", async () => {
  const calls = backend({ contract: "legacy" });
  await bridge().answers(context, [textarea, choice, plain], [{ question: "Plan?", section: "", answer: ["Plus"] }]);
  assert.equal(calls.length, 2);
  const retry = calls[1].body;
  assert.deepEqual(Object.keys(retry).sort(), ["job", "questions", "url"]);
  assert.equal("description" in retry.job, false);
  assert.equal(retry.questions[0].input, "text", "textarea becomes text");
  assert.ok(retry.questions.every((q) => !("helper" in q) && !("placeholder" in q) && !("required" in q)));
});

test("saves: application scope on the new contract; on an older backend the retry drops remember (job scope)", async () => {
  let calls = backend();
  await bridge().saveAnswer(context, textarea, ["Draft text"], "application");
  assert.equal(calls.length, 1); assert.equal(calls[0].body.remember, "application");
  calls = backend({ contract: "legacy" });
  await bridge().saveAnswer(context, textarea, ["Draft text"], "application");
  assert.equal(calls.length, 2);
  assert.equal("remember" in calls[1].body, false);
  assert.equal(calls[1].body.question.input, "text");
  calls = backend({ contract: "legacy" });
  await bridge().saveAnswer(context, plain, ["Value"]);
  assert.equal(calls.length, 2, "the job description alone is new to an older backend");
  assert.equal(calls[1].body.remember, "question", "question scope survives the retry");
});

test("other failures are not retried and carry their status and a readable detail", async () => {
  const calls = backend({ status: 500 });
  await assert.rejects(bridge().answers(context, [plain]), (error) => error instanceof BridgeError && error.status === 500 && error.message === "body.x: broken");
  assert.equal(calls.length, 1);
});

test("a value 422 (the answer budget) is raised, not retried in the old shape that would drop drafts and suggestions", async () => {
  const calls = backend({ status: 422, detail: [{ type: "value_error", loc: ["body"], msg: "Value error, form exceeds answer budget" }] });
  await assert.rejects(bridge().answers(context, [textarea, plain], [{ question: "Plan?", section: "", answer: ["Plus"] }]),
    (error) => error instanceof BridgeError && error.status === 422 && /answer budget/.test(error.message));
  assert.equal(calls.length, 1);
});

test("a save whose value is rejected (422 too long) is raised, not retried without remember", async () => {
  const calls = backend({ status: 422, detail: [{ type: "string_too_long", loc: ["body", "answer", 0], msg: "String should have at most 500 characters" }] });
  await assert.rejects(bridge().saveAnswer(context, plain, ["x".repeat(700)], "application"), (error) => error.status === 422 && /at most 500/.test(error.message));
  assert.equal(calls.length, 1);
});

/** The backend's own measure, written independently: model_dump_json() writes every default field. */
function pythonDumpLength(body) {
  const job = { posting_id: "", title: "", company: "", country: "", city: "", location: "", text: "", description: "", ...body.job };
  const questions = body.questions.map((q) => ({ ref: q.ref, question: q.question, section: q.section ?? "", kind: q.kind, input: q.input ?? null,
    options: q.options, multi: q.multi, placeholder: q.placeholder ?? "", helper: q.helper ?? "", max_length: q.max_length ?? null,
    min_length: q.min_length ?? null, step: q.step ?? null, min: q.min ?? null, max: q.max ?? null, required: q.required ?? null }));
  const answered = (body.answered || []).map((a) => ({ question: a.question, section: a.section ?? "", answer: a.answer }));
  return JSON.stringify({ url: body.url, job, questions, features: body.features || [], answered }).length;
}

test("answered is trimmed against the body as the backend measures it (every default field written out)", async () => {
  const calls = backend();
  const questions = Array.from({ length: 60 }, (_, i) => ({ ref: `q${i}`, kind: "choice", question: `Pick ${i}?`, section: "", options: ["A", "B"], multi: false, current: [] }));
  const big = { ...context, job: { ...context.job, text: "t".repeat(2000), description: "d".repeat(4000) } };
  const answered = Array.from({ length: 60 }, (_, i) => ({ question: `Q${i} ${"x".repeat(450)}`, section: "s".repeat(400), answer: Array(3).fill("y".repeat(480)) }));
  await bridge().answers(big, questions, answered);
  const sent = calls[0].body;
  assert.ok(sent.answered?.length, "some context still fits");
  assert.ok(sent.answered.length < 60, "the estimate must have trimmed");
  assert.ok(pythonDumpLength(sent) <= 95000, `backend would count ${pythonDumpLength(sent)}`);
  assert.ok(backendSize(sent) >= pythonDumpLength(sent), "the estimate never undercounts");
});
