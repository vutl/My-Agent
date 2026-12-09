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
