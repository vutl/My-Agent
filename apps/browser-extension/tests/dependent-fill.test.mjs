// Real panel flow with in-process Chrome/HTTP boundaries; browser DOM regressions live in extension.test.
import assert from "node:assert/strict";
import { test } from "node:test";
import { panelHarness } from "./panel-harness.mjs";

function dependentPanel(extra = {}) {
  const questions = ["State", "City", "District", "Neighborhood"].map((question, i) => ({
    ref: `q${i + 1}`, kind: "choice", question, section: "Location", options: [`Answer ${i + 1}`], current: [], multi: false,
  }));
  return panelHarness({ questions, sections: false, immediateAnswers: true,
    discover: (current) => questions.filter((q, i) => i === 0 || current.get(questions[i - 1].ref)?.length),
    answers: (qs) => qs.map((q) => ({ ref: q.ref, answer: [q.options[0]], kind: "saved" })), ...extra });
}

test("one Fill discovers dependent questions, counts all passes, processes each ref once, and stops at three passes", async () => {
  const panel = dependentPanel();
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  assert.deepEqual(panel.answerRequests.map((qs) => qs.map((q) => q.ref)), [["q1"], ["q2"], ["q3"]]);
  assert.deepEqual(panel.messages.filter((m) => m.type === "choose").map((m) => m.question.ref), ["q1", "q2", "q3"]);
  assert.match(panel.elements.get("status").textContent, /Questions: Filled 3 of 3 questions/);
  assert.match(panel.elements.get("questions").textContent, /Filled \(3\)/);
  assert.deepEqual(panel.current.get("q4"), []);
});

for (const navigate of [false, true]) test(`second-pass answers are discarded on ${navigate ? "navigation" : "Cancel"}`, async () => {
  const panel = dependentPanel({ immediateAnswers: false, holdAnswersAt: 2 });
  await panel.connected.promise;
  const running = panel.elements.get("fill-all").click();
  await panel.arrived.promise;
  if (navigate) panel.navigate(); else panel.elements.get("cancel").click();
  panel.held.resolve(); await running;
  assert.deepEqual(panel.messages.filter((m) => m.type === "choose").map((m) => m.question.ref), ["q1"]);
  assert.deepEqual(panel.audits.filter((event) => event.action === "answer").map((event) => event.ref), ["q1"]);
  assert.equal(panel.elements.get("questions").textContent, "");
});

test("dependent flat fields use fresh profile keys and preserve cumulative counts without refilling old refs", async () => {
  const filled = new Set();
  const field = (ref, key) => ({ ref, key, label: key, kind: "text", owner: filled.has(ref) ? "aya" : "empty", value: "" });
  const panel = panelHarness({ sections: false, questions: [], immediateAnswers: true,
    fields: () => [field("f1", "linkedin"), ...(filled.has("f1") ? [field("f2", "github")] : [])],
    values: { linkedin: "https://linkedin.example/alex", github: "https://github.example/alex" },
    fill: (actions) => actions.map((a) => { filled.add(a.ref); return { ...a, label: a.key, action: "fill", outcome: "filled" }; }),
  });
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  assert.deepEqual(panel.messages.filter((m) => m.type === "fill").flatMap((m) => m.actions.map((a) => a.ref)), ["f1", "f2"]);
  assert.match(panel.elements.get("status").textContent, /Filled 2 of 2 fields/);
});

test("an unchanged pass stops without requesting the same unanswered question again", async () => {
  const panel = panelHarness({ sections: false, immediateAnswers: true, answers: [{ ref: "q1", answer: [], kind: "none" }] });
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  assert.equal(panel.answerRequests.length, 1);
});
