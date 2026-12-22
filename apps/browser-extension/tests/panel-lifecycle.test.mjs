import assert from "node:assert/strict";
import { test } from "node:test";
import { panelHarness } from "./panel-harness.mjs";

for (const navigate of [false, true]) {
  test(`delayed answers are discarded after ${navigate ? "navigation" : "a visible Cancel click"}`, { timeout: 2000 }, async () => {
    const panel = panelHarness();
    await panel.connected.promise;
    const running = panel.elements.get("fill-all").click();
    try {
      await panel.arrived.promise;
      assert.equal(panel.elements.get("fill-all").disabled, true);
      if (navigate) panel.navigate();
      else {
        assert.equal(panel.elements.get("cancel").visible, true, "Cancel stays visible after section progress finishes");
        panel.elements.get("cancel").click();
        assert.ok(panel.messages.some((message) => message.type === "cancel"));
      }
    } finally {
      panel.held.resolve();
      await running;
    }
    assert.equal(panel.elements.get("fill-all").disabled, false);
    assert.equal(panel.elements.get("cancel").visible, false);
    assert.ok(!panel.messages.some((message) => message.type === "choose"));
    assert.ok(!panel.audits.some((event) => event.action === "answer"));
    assert.ok(panel.elements.get("questions").children.every((group) => group.children.length === 1), "no question or field rows after cancellation");
  });
}

const nodes = (root) => [root, ...root.children.flatMap(nodes)];
const questionSet = [
  { ref: "q1", kind: "choice", question: "Choose a plan", section: "", options: ["Free", "Plus"], current: [], multi: false },
  { ref: "q2", kind: "text", input: "number", question: "Your expected hourly rate?", section: "", options: [], current: [], multi: false },
  { ref: "q3", kind: "choice", question: "Do you own an account?", section: "", options: ["yes", "no"], current: [], multi: false },
];
async function filledPanel(extra = {}) {
  const panel = panelHarness({ immediateAnswers: true, questions: questionSet, answers: [
    { ref: "q1", answer: ["Plus"], kind: "fact", reason: "fixture" },
    { ref: "q2", answer: [], kind: "none", reason: "evidence_missing" },
    { ref: "q3", answer: [], kind: "none", reason: "evidence_missing" },
  ], ...extra });
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  return panel;
}

test("one Fill from fresh panel applies a fact then inline Q3 writes before save with the original context", async () => {
  const panel = await filledPanel();
  assert.equal(panel.elements.has("scan"), false);
  assert.ok(panel.messages.some((m) => m.type === "scan"));
  assert.equal(panel.order.join(","), "write");
  const groups = panel.elements.get("questions").children;
  assert.equal(groups[0].children[0].textContent, "Needs you (2)");
  assert.equal(groups[2].children[0].textContent, "Filled (1)"); assert.equal(groups[2].open, false);
  const yes = nodes(groups[0]).find((node) => node.textContent === "yes");
  await yes.click();
  assert.equal(panel.order.join(","), "write,write,save");
  const choices = panel.messages.filter((m) => m.type === "choose");
  assert.deepEqual(choices[0].context, choices[1].context);
  assert.match(panel.elements.get("status").textContent, /Applied and verified.*Saved/);
});

for (const change of ["prose", "title", "posting", "url"]) test(`inline action refuses changed ${change} before either write or save`, async () => {
  const panel = await filledPanel(); panel.changeContext(change);
  await nodes(panel.elements.get("questions")).find((node) => node.textContent === "yes").click();
  assert.equal(panel.order.join(","), "write");
  assert.match(panel.elements.get("status").textContent, /Application changed/);
});

test("a persistence failure retains verified write and reports the failure separately", async () => {
  const panel = await filledPanel({ saveError: true });
  await nodes(panel.elements.get("questions")).find((node) => node.textContent === "yes").click();
  assert.equal(panel.order.join(","), "write,write,save");
  assert.match(panel.elements.get("status").textContent, /Applied and verified, but saving failed: storage unavailable/);
});

for (const [reason, prefix] of [
  ["similar_saved", "Like your answer to"],
  ["inferred_from_saved", "Like your answer to"],
  ["inferred_from_profile", "From your profile"],
]) test(`${reason} displays its source in Check these and saves after confirmation`, async () => {
  const source = "Do you have an active personal account?";
  const panel = await filledPanel({ answers: [
    { ref: "q3", answer: ["yes"], kind: "guess", reason, source },
  ] });
  const questions = panel.elements.get("questions");
  const check = questions.children.find((group) => group.dataset.group === "Check these");
  assert.equal(check.children[0].textContent, "Check these (1)");
  assert.ok(nodes(check).some((node) => node.textContent === `${prefix}: “${source}”`));
  // The guess is applied to the page at once (never submitted); confirming only saves it for next time.
  assert.ok(panel.messages.some((message) => message.type === "choose"));
  assert.ok(nodes(check).some((node) => /Aya’s guess: yes · Applied and verified/.test(node.textContent)));
  assert.ok(!panel.order.includes("save"));
  await nodes(check).find((node) => node.visible && node.textContent === "Correct — save").click();
  assert.equal(panel.order.at(-1), "save");
  assert.equal(questions.children.find((group) => group.dataset.group === "Filled").children[0].textContent, "Filled (1)");
});

test("saved confirmation is one spaced source chip without a repeated saved tag", async () => {
  const panel = await filledPanel();
  await nodes(panel.elements.get("questions")).find((node) => node.textContent === "yes").click();
  const detail = nodes(panel.elements.get("questions")).find((node) => node.className === "detail" && node.textContent.includes("Saved for this context"));
  assert.ok(detail);
  const chip = detail.children.find((node) => node.className === "source-tag");
  assert.equal(chip.textContent, "Saved for this context");
  assert.equal(detail.children.at(-2).textContent, " ");
  assert.equal((detail.textContent.match(/saved/gi) || []).length, 1);
  assert.equal((panel.elements.get("status").textContent.match(/saved/gi) || []).length, 1);
});

test("reused saved answers have a separate source chip with text spacing", async () => {
  const panel = await filledPanel({ answers: [{ ref: "q1", answer: ["Plus"], kind: "saved" }] });
  const detail = nodes(panel.elements.get("questions")).find((node) => node.className === "detail" && node.textContent.startsWith("Plus"));
  assert.match(detail.textContent, /Plus saved/);
  assert.equal(detail.children.find((node) => node.className === "source-tag").textContent, "saved");
});

const group = (panel, name) => panel.elements.get("questions").children.find((g) => g.dataset.group === name);
const button = (root, text) => nodes(root).find((node) => node.tag === "button" && node.textContent === text);
const essay = { ref: "q1", kind: "text", input: "textarea", question: "Why do you want to join?", section: "Questions", options: [], current: [], multi: false };
const plan = { ref: "q2", kind: "choice", question: "Which plan are you on?", section: "", options: ["Free", "Plus"], current: [], multi: false };
const years = { ref: "q3", kind: "text", input: "number", question: "Years of experience", section: "", options: [], current: [], multi: false };
const draftText = "I built retrieval evaluation tools in my research group. ".repeat(8).trim();
const draftAnswer = { ref: "q1", answer: [draftText], kind: "guess", draft: true, confidence: "confident", reason: "drafted_from_profile",
  why: "Based on your research projects.", sources: [{ type: "profile", label: "Project Alpha" }] };
async function reasoningPanel(questions, answers, extra = {}) {
  const panel = panelHarness({ immediateAnswers: true, sections: false, questions, answers, ...extra });
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  return panel;
}

test("a draft is written but not saved during Fill; its row shows chip, preview, why and source; Looks good saves the current value for this job", async () => {
  const panel = await reasoningPanel([essay], [draftAnswer]);
  assert.equal(panel.order.join(","), "write", "applied once, never saved during Fill");
  const check = group(panel, "Check these");
  assert.equal(check.children[0].textContent, "Check these (1)");
  assert.ok(nodes(check).some((node) => node.className === "draft" && node.textContent === "Draft — check before submitting"));
  const body = nodes(check).find((node) => node.className === "draft-text");
  assert.equal(body.textContent, `${draftText.slice(0, 200)}…`);
  await button(check, "Show more").click();
  assert.equal(body.textContent, draftText);
  assert.ok(button(check, "Show less"));
  assert.ok(nodes(check).some((node) => node.className === "why" && node.textContent === "Based on your research projects."));
  assert.ok(nodes(check).some((node) => node.className === "source" && node.textContent === "Drafted from your profile: “Project Alpha”"));
  assert.match(panel.elements.get("status").textContent, /Filled 1 of 1 questions\. 1 draft to check\./);
  const event = panel.audits.find((e) => e.action === "answer");
  assert.equal(event.draft, true); assert.equal(event.confidence, "confident");
  assert.ok(!JSON.stringify(panel.audits).includes("retrieval"), "audit never carries answer text");
  panel.current.set("q1", ["My edited draft."]);
  await button(check, "Looks good — save for this job").click();
  assert.equal(panel.order.join(","), "write,save", "Looks good saves without writing again");
  assert.deepEqual(panel.saveRequests.at(-1).answer, ["My edited draft."]);
  assert.equal(panel.saveRequests.at(-1).remember, "application");
  assert.equal(panel.saveRequests.at(-1).question.input, "textarea");
  assert.equal(group(panel, "Filled").children[0].textContent, "Filled (1)");
  assert.match(panel.elements.get("status").textContent, /Draft saved for this job/);
});

test("a suggestion is not written during Fill, waits in Needs you, and Apply writes then saves", async () => {
  const panel = await reasoningPanel([plan], [{ ref: "q2", answer: ["Plus"], kind: "suggest", confidence: "unsure", reason: "inferred_from_profile",
    why: "Your profile mentions a paid plan." }]);
  assert.ok(!panel.messages.some((m) => m.type === "choose"), "suggestions are never auto-applied");
  const needs = group(panel, "Needs you");
  assert.equal(needs.children[0].textContent, "Needs you (1)");
  assert.ok(nodes(needs).some((node) => node.textContent === "Aya suggests: Plus"));
  assert.ok(nodes(needs).some((node) => node.className === "why" && node.textContent === "Your profile mentions a paid plan."));
  assert.equal(button(needs, "Plus")["aria-pressed"], "true", "the editor pre-highlights the suggestion");
  assert.match(panel.elements.get("status").textContent, /Filled 0 of 1 questions\. 1 need you\./);
  await button(needs, "Apply").click();
  assert.equal(panel.order.join(","), "write,save");
  assert.deepEqual(panel.messages.filter((m) => m.type === "choose").at(-1).answer, ["Plus"]);
  assert.equal(panel.saveRequests.at(-1).remember, "question");
  assert.equal(group(panel, "Filled").children[0].textContent, "Filled (1)");
});

test("a volatile guess is confirmed with application scope; non-volatile with question scope", async () => {
  const panel = await reasoningPanel([years, plan], [
    { ref: "q3", answer: ["3"], kind: "guess", confidence: "confident", volatile: true, reason: "derived_from_profile", sources: [{ type: "derived", label: "Work and research years" }] },
    { ref: "q2", answer: ["Plus"], kind: "guess", confidence: "confident", reason: "inferred_from_profile" },
  ]);
  const check = group(panel, "Check these");
  assert.ok(nodes(check).some((node) => node.textContent === "Worked out from your profile: “Work and research years”"));
  const rows = check.children.slice(1);
  await button(rows[0], "Correct — save").click();
  assert.equal(panel.saveRequests.at(-1).remember, "application");
  await button(rows[1], "Correct — save").click();
  assert.equal(panel.saveRequests.at(-1).remember, "question");
});

test("status counts suggestions and unanswered rows as need-you and reports drafts", async () => {
  const panel = await reasoningPanel([essay, plan, years], [draftAnswer,
    { ref: "q2", answer: ["Free"], kind: "suggest", reason: "inferred_from_profile" },
    { ref: "q3", answer: [], kind: "none", reason: "draft_unsupported" }]);
  assert.match(panel.elements.get("status").textContent, /Questions: Filled 1 of 3 questions\. 1 draft to check\. 2 need you\./);
  assert.ok(nodes(group(panel, "Needs you")).some((node) => /write it yourself/.test(node.textContent)));
});

test("the first request asks for reasoning; pass 2 sends earlier answers as context, drafts as a marker", async () => {
  const late = { ref: "q4", kind: "choice", question: "Which tier next?", section: "", options: ["Free", "Plus"], current: [], multi: false };
  const panel = await reasoningPanel([essay, plan, late], (questions) => questions.map((q) => q.ref === "q1" ? draftAnswer
    : q.ref === "q2" ? { ref: "q2", answer: ["Plus"], kind: "fact", reason: "fixture" } : { ref: q.ref, answer: [], kind: "none", reason: "evidence_missing" }),
  { discover: (current) => current.get("q2").length ? [essay, plan, late] : [essay, plan] });
  assert.equal(panel.answerBodies.length, 2);
  const [first, second] = panel.answerBodies;
  assert.deepEqual(first.features, ["reasoning"]);
  assert.equal(first.answered, undefined);
  assert.equal(first.questions[0].input, "textarea");
  assert.deepEqual(second.questions.map((q) => q.ref), ["q4"]);
  assert.deepEqual(second.answered, [
    { question: "Why do you want to join?", section: "Questions", answer: ["[draft]"] },
  ], "rule answers (facts) stay out: Aya already holds the profile");
});

test("the text editor is a textarea for long answers and takes maxLength from the question", async () => {
  const limited = { ...essay, maxLength: 300 };
  const headline = { ref: "q5", kind: "text", input: "text", question: "Headline", section: "", options: [], current: [], multi: false };
  const panel = await reasoningPanel([limited, headline, { ...essay, ref: "q6", question: "Anything else?" }], (questions) =>
    questions.map((q) => ({ ref: q.ref, answer: [], kind: "none", reason: "evidence_missing" })));
  const needs = group(panel, "Needs you");
  const editors = nodes(needs).filter((node) => node["aria-label"] === "Your answer");
  assert.deepEqual(editors.map((node) => [node.tag, node.maxLength]), [["textarea", 300], ["input", 500], ["textarea", 5000]]);
  const counter = nodes(needs).find((node) => node.className === "counter");
  editors[0].value = "abc"; editors[0].listeners.get("input")();
  assert.equal(counter.textContent, "3/300");
});

test("a save refused for lack of a job identity is reported and the row stays where it was", async () => {
  const panel = await reasoningPanel([plan], [{ ref: "q2", answer: ["Plus"], kind: "suggest", reason: "inferred_from_profile" }],
    { saveResult: { saved: false, applicable: false, reason: "no_job_identity" } });
  await button(group(panel, "Needs you"), "Apply").click();
  assert.match(panel.elements.get("status").textContent, /saving failed: Aya can’t tell which job this is/);
  assert.equal(group(panel, "Filled").children.length, 1, "nothing is reported as saved");
});

test("answered context leaves out text the user typed on the page but keeps page choices", async () => {
  const typed = { ...years, current: ["private typed value"] };
  const chosen = { ...plan, current: ["Free"] };
  const late = { ref: "q4", kind: "choice", question: "Which tier next?", section: "", options: ["Free", "Plus"], current: [], multi: false };
  const fact = { ref: "q7", kind: "choice", question: "Can you travel?", section: "", options: ["Yes", "No"], current: [], multi: false };
  const panel = await reasoningPanel([typed, chosen, fact, late], (questions) => questions.map((q) => q.ref === "q7"
    ? { ref: "q7", answer: ["Yes"], kind: "fact", reason: "fixture" } : { ref: q.ref, answer: [], kind: "none", reason: "evidence_missing" }),
  { discover: (current) => current.get("q7").length ? [typed, chosen, fact, late] : [typed, chosen, fact] });
  assert.deepEqual(panel.answerBodies[1].answered, [
    { question: "Which plan are you on?", section: "", answer: ["Free"] },
  ]);
  assert.ok(!JSON.stringify(panel.answerBodies).includes("private typed value"));
});

test("answered context never carries self-ID, authorization, sponsorship or pay rows, whoever answered them", async () => {
  const gender = { ref: "q10", kind: "choice", question: "Gender", section: "Voluntary self-identification", options: ["Female", "Male", "Decline"], current: ["Female"], multi: false };
  const disability = { ref: "q11", kind: "choice", question: "Do you have a condition?", section: "", options: ["Yes, I have a disability", "No"], current: ["Yes, I have a disability"], multi: false };
  const sponsor = { ref: "q12", kind: "choice", question: "Will you require sponsorship?", section: "", options: ["Yes", "No"], current: [], multi: false };
  const pay = { ref: "q13", kind: "choice", question: "Expected range", section: "", options: ["$100k-$120k", "$120k-$140k"], current: ["$120k-$140k"], helper: "Annual salary", multi: false };
  const okRow = { ...plan, current: ["Free"] };
  const late = { ref: "q4", kind: "choice", question: "Which tier next?", section: "", options: ["Free", "Plus"], current: [], multi: false };
  const all = [gender, disability, sponsor, pay, okRow];
  const panel = await reasoningPanel(all, (questions) => questions.map((q) => q.ref === "q12"
    ? { ref: "q12", answer: ["Yes"], kind: "guess", reason: "inferred_from_profile" } : { ref: q.ref, answer: [], kind: "none", reason: "evidence_missing" }),
  { discover: (current) => current.get("q12").length ? [...all, late] : all });
  assert.equal(panel.answerBodies.length, 2);
  assert.deepEqual(panel.answerBodies[1].answered, [{ question: "Which plan are you on?", section: "", answer: ["Free"] }]);
  const sent = JSON.stringify(panel.answerBodies[1].answered);
  for (const word of ["Female", "disability", "sponsorship", "120k"]) assert.ok(!sent.includes(word), word);
});

test("Looks good refuses a draft longer than the field's cap without calling Aya", async () => {
  const headline = { ref: "q5", kind: "text", input: "text", question: "Tell us about yourself", section: "", options: [], current: [], multi: false };
  const panel = await reasoningPanel([headline], [{ ...draftAnswer, ref: "q5", answer: ["A short draft from the profile."] }]);
  panel.current.set("q5", ["x".repeat(700)]);
  await button(group(panel, "Check these"), "Looks good — save for this job").click();
  assert.equal(panel.saveRequests.length, 0, "nothing is sent");
  assert.match(panel.elements.get("status").textContent, /holds 700 characters; Aya can save at most 500/);
  const limited = { ...essay, maxLength: 300 };
  const second = await reasoningPanel([limited], [draftAnswer]);
  second.current.set("q1", ["y".repeat(301)]);
  await button(group(second, "Check these"), "Looks good — save for this job").click();
  assert.equal(second.saveRequests.length, 0);
  assert.match(second.elements.get("status").textContent, /at most 300/);
});

test("a live counter changing the page text does not block Looks good when the job has an identity", async () => {
  const panel = panelHarness({ immediateAnswers: true, sections: false, questions: [essay], answers: [draftAnswer] });
  panel.page.job.posting_id = "123"; panel.page.job.text = "Application Why do you want to join? 0/3000";
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  panel.page.job.text = "Application Why do you want to join? 455/3000 Looks great";
  panel.current.set("q1", ["My edited draft."]);
  await button(group(panel, "Check these"), "Looks good — save for this job").click();
  assert.deepEqual(panel.saveRequests.at(-1)?.answer, ["My edited draft."]);
  assert.match(panel.elements.get("status").textContent, /Draft saved for this job/);
});

test("without a posting id or company the page text is the identity, but a counter change alone is not a new job", async () => {
  const panel = panelHarness({ immediateAnswers: true, sections: false, questions: [essay], answers: [draftAnswer] });
  panel.page.job.text = "Application 0/3000";
  await panel.connected.promise; await panel.elements.get("fill-all").click();
  panel.page.job.text = "Application 120/3000";
  await button(group(panel, "Check these"), "Looks good — save for this job").click();
  assert.equal(panel.saveRequests.length, 1);
});
