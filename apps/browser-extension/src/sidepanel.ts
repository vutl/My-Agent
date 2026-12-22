/**
 * Side panel: pair with Aya, scan the current page, fill one field or the whole form, upload a CV.
 * Page text (labels, options) is untrusted: it is only ever written with textContent.
 */

import { Answer, Answered, Bridge, DocumentInfo, loadSettings, Remember, saveSettings } from "./bridge";
import { answerCap, DRAFT_PREVIEW } from "./form/limits";
import { sameJob } from "./form/job";
import { sensitiveText } from "./form/sensitive";
import type { ActionResult, Field, Scan } from "./form/types";
import type { ChoiceResult, PageContext, Question } from "./form/questions";
import type { Snapshot } from "./form/snapshot";
import type { Desired, ItemResult, Plan, PlanItem } from "./form/sections";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const FILE_KEYS = new Set(["resume", "cover_letter"]);

let bridge: Bridge | null = null;
let scan: Scan | null = null;
let values: Record<string, string> = {};
let documents: DocumentInfo[] = [];
let userCV = "";
let desired: Partial<Desired> | null = null;
let sectionPlan: Plan | null = null;
const confirmedIds = new Set<string>();
const flatOutcomes = new Map<string, ActionResult>();
type Group = "Needs you" | "Check these" | "Filled";
let flatRows: { ref: string; node: HTMLElement; group: Group }[] = [];
let questionRows: { node: HTMLElement; group: Group }[] = [];
let questionFields = new Set<string>();
let phaseRows: { node: HTMLElement; group: Group }[] = [];
let fieldStatus = "";
let sectionStatus = "";

function renderGroups() {
  const container = $("questions");
  container.replaceChildren();
  const rows = [...flatRows.filter((row) => !questionFields.has(row.ref)), ...phaseRows, ...questionRows];
  for (const name of ["Needs you", "Check these", "Filled"] as Group[]) {
    const groupRows = rows.filter((row) => row.group === name);
    const group = document.createElement("details"); group.open = name !== "Filled";
    group.className = "result-group"; group.dataset.group = name;
    const title = document.createElement("summary"); title.textContent = `${name} (${groupRows.length})`;
    group.append(title, ...groupRows.map((row) => row.node)); container.append(group);
  }
}

function status(text: string, kind: "info" | "error" | "ok" = "info") {
  const node = $("status");
  node.textContent = text;
  node.className = `status ${kind}`;
}

async function targetTab(): Promise<number> {
  const fromUrl = new URLSearchParams(location.search).get("tab");
  if (fromUrl) return Number(fromUrl);
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab?.id) throw new Error("no active tab");
  return tab.id;
}

interface Run { tabId: number; documentId: string; run: string; stopped: boolean; }
let activeRun: Run | null = null;
function checkRun(run = activeRun): void {
  if (run?.stopped || (run && activeRun !== run)) throw new Error("Cancelled or navigated away; scan again.");
}
async function send<T>(message: unknown): Promise<T> {
  const run = activeRun;
  checkRun(run);
  const tabId = run?.tabId ?? await targetTab();
  // Inject only when no live copy answers. A copy left from before the extension was reloaded is
  // orphaned (it no longer hears Aya), so the fresh copy must install even though the page has one.
  const alive = await chrome.tabs.sendMessage(tabId, { type: "ping" }).then((reply) => reply?.ok === true, () => false);
  if (!alive) await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
  checkRun(run);
  const ping = await chrome.tabs.sendMessage(tabId, { type: "ping" });
  if (run && ping.documentId !== run.documentId) { run.stopped = true; checkRun(run); }
  const reply = await chrome.tabs.sendMessage(tabId, { ...(message as object),
    ...(run ? { documentId: run.documentId, run: run.run } : {}) });
  checkRun(run);
  if (reply?.error) throw new Error(reply.error);
  return reply as T;
}

async function connect(): Promise<void> {
  await tryConnect();
  ($("pairing") as HTMLDetailsElement).open = !bridge;      // show the token field until paired
}

async function tryConnect(): Promise<void> {
  const settings = await loadSettings();
  ($("backend") as HTMLInputElement).value = settings.backend;
  ($("token") as HTMLInputElement).value = settings.token;
  if (!settings.token) {
    status("Paste the pairing token: cd backend && .venv/bin/python -m app.browser.pairing");
    return;
  }
  bridge = new Bridge(settings);
  try {
    const ping = await bridge.ping();
    documents = await bridge.documents();
    renderDocuments();
    status(ping.profile ? "Connected to Aya." : "Connected, but Aya has no career profile yet.", ping.profile ? "ok" : "error");
  } catch (error) {
    bridge = null;
    status(`Cannot reach Aya: ${(error as Error).message}`, "error");
  }
}

function slug(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "");
}

function renderDocuments(pageHint = "") {
  const select = $("cv") as HTMLSelectElement;
  select.replaceChildren();
  const hint = slug(pageHint);
  let preferred = "master";
  for (const document_ of documents) {
    const option = document.createElement("option");
    option.value = document_.id;
    option.textContent = document_.id === "master" ? "Master CV" : `${document_.company} — ${document_.title}`;
    select.append(option);
    if (preferred === "master" && document_.company && hint.includes(slug(document_.company))) preferred = document_.id;
  }
  select.value = documents.some((item) => item.id === userCV) ? userCV : preferred;
}

function stateOf(field: Field): "todo" | "done" | "error" {
  if (field.error) return "error";
  return field.owner === "empty" ? "todo" : "done";
}

function render() {
  flatRows = [];
  if (!scan) return;
  const resolved = scan.fields.filter((field) => field.key);
  const open = scan.fields.filter((field) => field.owner === "empty");
  $("summary").textContent =
    `${scan.fields.length} fields · ${resolved.length} matched to your profile · ${open.length} still empty` +
    (scan.frames.some((frame) => frame.crossOrigin) ? " · this page embeds a form from another site: open it directly" : "");
  for (const field of scan.fields) {
    const row = document.createElement("div");
    row.className = `field ${stateOf(field)}`;
    const label = document.createElement("div");
    label.className = "label";
    label.textContent = (field.label || field.name || "(no label)") + (field.required ? " *" : "");
    const detail = document.createElement("div");
    detail.className = "detail";
    const value = !field.key ? "" : field.key === "resume" ? ($("cv") as HTMLSelectElement).selectedOptions[0]?.textContent || ""
      : FILE_KEYS.has(field.key) ? "" : values[field.key];
    detail.textContent = !field.key ? `you fill this (${field.rule})`
      : field.key === "cover_letter" ? "cover letter: you attach this (Aya does not write cover letters yet)"
      : `${field.key}${value ? `: ${value}` : " (no value in profile)"}`;
    row.append(label, detail);
    if (field.error) {
      const error = document.createElement("div");
      error.className = "error";
      error.textContent = field.error;
      row.append(error);
    }
    if (field.key && field.owner !== "user" && value) {
      const button = document.createElement("button");
      button.textContent = field.key === "resume" ? "Upload CV" : "Fill";
      button.addEventListener("click", () => exclusive(() => run([field])));
      row.append(button);
    }
    const outcome = flatOutcomes.get(field.ref);
    if (outcome && (outcome.outcome !== "filled" || outcome.reason === "already_set")) detail.textContent += ` · ${REASONS[outcome.reason || ""] || outcome.reason || outcome.error || outcome.outcome}`;
    flatRows.push({ ref: field.ref, node: row, group: field.owner === "empty" || !!field.error || outcome?.outcome === "failed" ? "Needs you" : "Filled" });
  }
  renderGroups();
}

async function doScan(): Promise<Scan> {
  confirmedIds.clear();
  scan = await send<Scan>({ type: "scan" });
  renderDocuments(`${scan.title} ${scan.url}`);
  const keys = [...new Set(scan.fields.map((field) => field.key).filter((key): key is string => !!key && !FILE_KEYS.has(key)))];
  values = bridge ? await bridge.values(keys) : {};
  checkRun();
  render();
  await highlight();
  if (bridge) {
    desired ??= await bridge.entries();
    checkRun();
    sectionPlan = await send<Plan>({ type: "plan-sections", desired });
    renderSections();
  }
  return scan;
}

const ACTION_TEXT: Record<PlanItem["action"], string> = {
  add: "Aya adds this entry", fill: "Aya fills the empty fields", ok: "already matches your profile",
  update: "the page has different values: tick to replace them", extra: "on the page, not in your profile: tick to remove it",
};

function renderSections() {
  const box = $("sections");
  box.replaceChildren();
  if (!sectionPlan?.adapter) return;
  const applicable = sectionPlan.items.some((item) => (item.auto && item.action !== "ok") || confirmedIds.has(item.id));
  $("apply-sections").hidden = !applicable;
  const heading = document.createElement("h2");
  heading.textContent = "Sections";
  box.append(heading);
  for (const section of sectionPlan.sections) {
    const items = sectionPlan.items.filter((item) => item.section === section.kind);
    if (!items.length) continue;
    const title = document.createElement("div");
    title.className = "section-title";
    title.textContent = `${section.title} · page ${section.page} · profile ${section.profile}`;
    box.append(title);
    for (const item of items) {
      const row = document.createElement("div");
      row.className = `field ${item.action === "ok" ? "done" : item.auto ? "todo" : "error"}`;
      const label = document.createElement("div");
      label.className = "label";
      label.textContent = item.label;
      const detail = document.createElement("div");
      detail.className = "detail";
      detail.textContent = ACTION_TEXT[item.action];
      row.append(label, detail);
      for (const change of item.changes) {
        const line = document.createElement("div");
        line.className = "change";
        line.textContent = `${change.field}: ${change.from || "(empty)"} → ${change.to.split("\n")[0]}${change.to.includes("\n") ? " …" : ""}`;
        row.append(line);
      }
      if (!item.auto) {
        const tick = document.createElement("label");
        tick.className = "confirm";
        const box_ = document.createElement("input");
        box_.type = "checkbox";
        box_.checked = confirmedIds.has(item.id);
        box_.addEventListener("change", () => (box_.checked ? confirmedIds.add(item.id) : confirmedIds.delete(item.id)));
        tick.append(box_, document.createTextNode(item.action === "extra" ? " remove from this form" : " replace with my profile"));
        box_.addEventListener("change", () => renderSections());
        row.append(tick);
      }
      box.append(row);
    }
  }
}

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type !== "aya-progress") return;
  const bar = $("progress");
  bar.hidden = message.done >= message.total;
  ($("progress-bar") as HTMLElement).style.width = `${message.total ? Math.round((100 * message.done) / message.total) : 0}%`;
  $("progress-label").textContent = message.label ? `${message.done}/${message.total} · ${message.label}` : "";
});

const REASONS: Record<string, string> = {
  already_set: "already set",
  options_unavailable: "options could not be safely read; answer on the page",
  invalid_value: "answer does not meet the field’s limits",
  user_value: "your value is protected; edit it on the page",
  no_present_option: "this form has no 'Present': pick the expected graduation date",
  page_value: "the page already has a value; tick the item to replace it",
  no_matching_option: "no matching option in the list; pick it yourself",
  similar_saved: "Like your answer to",
  inferred_from_saved: "Like your answer to",
  inferred_from_profile: "From your profile",
  derived_from_profile: "Worked out from your profile",
  drafted_from_profile: "Drafted from your profile",
  unsafe_field: "Aya does not answer fields like this; fill it yourself",
};

async function runSections() {
  if (!bridge || !desired || !sectionPlan?.adapter) return false;
  const ids = sectionPlan.items.filter((item) => (item.auto && item.action !== "ok") || confirmedIds.has(item.id)).map((item) => item.id);
  if (!ids.length) return false;
  $("progress").hidden = false;
  const { results } = await send<{ results: ItemResult[] }>({ type: "apply-sections", desired, ids, confirmed: [...confirmedIds] });
  $("progress").hidden = true;
  const byId = new Map(sectionPlan.items.map((item) => [item.id, item]));
  await bridge.audit(results.map((result) => {
    const item = byId.get(result.id);
    const action = item?.action === "extra" ? "remove_entry" : item?.action === "update" ? "update_entry" : item?.action === "add" ? "add_entry" : "fill_entry";
    return { action, url: scan?.url || "", key: item?.section, label: item?.label, outcome: result.outcome,
             reason: result.fields.filter((field) => !field.ok).map((field) => `${field.field}:${field.reason}`).join(" ") };
  }));
  checkRun();
  const failed = results.filter((result) => result.outcome === "failed" || result.outcome === "partial");
  phaseRows = failed.map((result) => {
    const node = document.createElement("div"); node.className = "field";
    node.textContent = `${byId.get(result.id)?.label || "Section"}: ${result.fields.filter((f) => !f.ok).map((f) => REASONS[f.reason || ""] || `${f.field}: ${f.reason}`).join(", ")}`;
    return { node, group: "Needs you" as Group };
  });
  confirmedIds.clear();
  const why = (field: { field: string; reason?: string }) => REASONS[field.reason || ""] || `${field.field} ${field.reason}`;
  sectionStatus = `Sections: ${results.filter((r) => r.outcome === "done").length} of ${results.length} done.` +
    (failed.length ? ` Check: ${failed.map((r) => `${byId.get(r.id)?.label} (${r.fields.filter((f) => !f.ok).map(why).join(", ")})`).join("; ")}` : "");
  status(sectionStatus, failed.length ? "info" : "ok");
  await doScan();
  return results.some((result) => result.outcome === "done" || result.fields.some((field) => field.ok));
}

async function highlight() {
  if (!scan) return;
  // Orange: still empty. Green: filled. Red: the page reports an error.
  await send({ type: "highlight", refs: scan.fields.map((field) => ({ ref: field.ref, state: stateOf(field) })) });
}

async function run(fields: Field[]) {
  if (!bridge) { status("Pair with Aya first.", "error"); return false; }
  // Text/select values are compared against the live DOM by the actor. Files remain protected.
  const results: ActionResult[] = fields.filter((field) => field.key && field.owner === "user" && (FILE_KEYS.has(field.key) || !values[field.key]))
    .map((field) => ({ ref: field.ref, key: field.key!, label: field.label, action: field.key === "resume" ? "upload" : "fill",
      outcome: "skipped", reason: "user_value" }));
  const fills = fields.filter((field) => field.key && !FILE_KEYS.has(field.key) && values[field.key])
    .map((field) => ({ ref: field.ref, key: field.key!, value: values[field.key!] }));
  if (fills.length) results.push(...(await send<{ results: ActionResult[] }>({ type: "fill", actions: fills })).results);
  const resumeField = fields.find((field) => field.key === "resume" && field.owner !== "user");
  let sha256 = "";
  const documentId = ($("cv") as HTMLSelectElement).value;
  if (resumeField && documentId) {
    const file = await bridge.document(documentId);
    checkRun();
    sha256 = file.sha256;
    const reply = await send<{ results: ActionResult[] }>({
      type: "upload", ref: resumeField.ref, data: file.data, filename: file.filename, mime: "application/pdf",
    });
    results.push(...reply.results);
  }
  for (const result of results) flatOutcomes.set(result.ref, result);
  const url = scan?.url || "";
  await bridge.audit(results.map((result) => ({
    action: result.action, url, ref: result.ref, key: result.key, label: result.label, outcome: result.outcome,
    reason: result.reason || result.error, document: result.action === "upload" ? documentId : undefined,
    sha256: result.action === "upload" ? sha256 : undefined,
  })));
  checkRun();
  const allResults = [...flatOutcomes.values()];
  const filled = allResults.filter((result) => result.outcome === "filled").length;
  const alreadySet = allResults.filter((result) => result.outcome === "filled" && result.reason === "already_set");
  const skipped = allResults.filter((result) => result.outcome !== "filled");
  fieldStatus = (allResults.length ? `Filled ${filled} of ${allResults.length} fields.` : "") +
    (alreadySet.length ? ` Already set: ${alreadySet.map((r) => r.label || r.key).join(", ")}.` : "") +
    (skipped.length ? ` Skipped: ${skipped.map((r) => `${r.label || r.key} (${r.reason || r.error || r.outcome})${REASONS[r.reason || ""] ? `: ${REASONS[r.reason || ""]}` : ""}`).join(", ")}` : "");
  status(fieldStatus || "Fields checked.",
    skipped.length ? "info" : "ok");
  await doScan();
  return results.some((result) => result.outcome === "filled" && result.reason !== "already_set");
}

interface QuestionRow { question: Question; answer: Answer; outcome: string; }
const APPLIED = "Applied and verified";
const NO_JOB_IDENTITY = "Aya can’t tell which job this is (no posting id, or title and company), so the answer was not saved";

/**
 * Earlier passes' answers, sent as read-only context. Text the user typed on the page stays out (only
 * choices are read from the page); long text and drafts go as a marker only, never their text. Rule
 * answers (`fact`: authorization, self-identification…) stay out, since Aya already holds the profile, and
 * so does any row about a sensitive topic (self-ID, visas, pay, age…), whoever answered it.
 */
function answeredContext(rows: QuestionRow[]): Answered[] {
  return rows.flatMap((row) => {
    if (row.answer.kind === "fact") return [];
    const applied = row.outcome === APPLIED;
    const value = applied ? row.answer.answer : row.question.kind === "choice" ? row.question.current : [];
    if (!value.length || value.every((v) => !v.trim())) return [];
    const q = row.question;
    if (sensitiveText(q.question, q.section, q.helper, q.placeholder, ...q.options, ...value)) return [];
    const marker = applied && !!row.answer.draft || row.question.input === "textarea";
    return [{ question: row.question.question, section: row.question.section, answer: marker ? ["[draft]"] : value }];
  });
}
/** Audit carries whether an answer was a draft and how sure Aya was, never the answer text. */
const answerAudit = (answer: Answer) => ({ ...(answer.draft ? { draft: true } : {}), ...(answer.confidence ? { confidence: answer.confidence } : {}) });

async function runQuestions(seen = new Set<string>(), rows: QuestionRow[] = []) {
  if (!bridge) return false;
  const context = await send<PageContext>({ type: "job-context" });
  const discovered = await send<Question[]>({ type: "scan-questions" });
  const questions: Question[] = [];
  const unread: Question[] = [];
  for (const question of discovered) {
    if (seen.has(question.ref)) continue;
    seen.add(question.ref);
    const fresh = await send<Question | null>({ type: "read-options", ref: question.ref });
    if (fresh) questions.push({ ...fresh, fieldRefs: question.fieldRefs });
    else unread.push(question);
  }
  // One answers call per pass that finds new questions; earlier passes ride along for consistency.
  const answers = questions.length ? await bridge.answers(context, questions, answeredContext(rows)) : [];
  checkRun();
  let changed = false;
  for (const ref of [...questions, ...unread].flatMap((q) => q.fieldRefs || [])) questionFields.add(ref);
  for (const question of [...questions, ...unread]) {
    const answer: Answer = answers.find((a) => a.ref === question.ref) || { ref: question.ref, answer: [], kind: "none", reason: unread.includes(question) ? "options_unavailable" : "evidence_missing" };
    let result: ChoiceResult = { ok: false, reason: "none" };
    // Facts, saved answers and confident guesses (drafts included) are written now; suggestions wait for Apply.
    if (["fact", "saved", "guess"].includes(answer.kind) && answer.answer.length) {
      result = await send<ChoiceResult>({ type: "choose", question, answer: answer.answer, context });
      changed ||= result.ok && JSON.stringify(question.current.slice().sort()) !== JSON.stringify(answer.answer.slice().sort());
    }
    rows.push({ question, answer, outcome: result.ok ? APPLIED : result.reason === "none" ? "You choose" : `Kept current value (${result.reason})` });
    await bridge.audit([{ action: "answer", ref: question.ref, outcome: result.ok ? "filled" : "skipped", reason: result.reason, ...answerAudit(answer) }]);
    checkRun();
  }
  renderQuestions(context, rows);
  const applied = rows.filter((r) => r.outcome === APPLIED).length;
  const drafts = rows.filter((r) => r.outcome === APPLIED && r.answer.draft).length;
  const needYou = rows.length - applied;
  const questionSentence = rows.length
    ? `Questions: Filled ${applied} of ${rows.length} questions.` + (drafts ? ` ${drafts} draft${drafts === 1 ? "" : "s"} to check.` : "")
      + (needYou ? ` ${needYou} need you.` : "")
    : "Questions: No screening questions found.";
  status([fieldStatus, sectionStatus, questionSentence].filter(Boolean).join(" "));
  return changed;
}

function sourceChip(detail: HTMLElement, text: string) {
  const chip = document.createElement("span"); chip.className = "source-tag"; chip.textContent = text;
  detail.append(document.createTextNode(" "), chip);
}
function line(className: string, text: string): HTMLElement {
  const node = document.createElement("div"); node.className = className; node.textContent = text;
  return node;
}
/** Aya's one-line reason and where the answer came from. Page and model text only ever go through textContent. */
function reasonLines(answer: Answer): HTMLElement[] {
  const out: HTMLElement[] = [];
  if (answer.why) out.push(line("why", answer.why));
  const labels = answer.sources?.length ? answer.sources.map((source) => source.label) : answer.source ? [answer.source] : [];
  if (labels.length && REASONS[answer.reason]) out.push(line("source", `${REASONS[answer.reason]}: ${labels.map((label) => `“${label}”`).join(", ")}`));
  return out;
}
/** First DRAFT_PREVIEW characters of a long answer, with Show more / Show less. */
function preview(text: string): HTMLElement[] {
  const body = line("draft-text", text);
  if (text.length <= DRAFT_PREVIEW) return [body];
  let open = false;
  const toggle = document.createElement("button"); toggle.className = "show-more";
  const paint = () => { body.textContent = open ? text : `${text.slice(0, DRAFT_PREVIEW)}…`; toggle.textContent = open ? "Show less" : "Show more"; };
  toggle.addEventListener("click", () => { open = !open; paint(); });
  paint();
  return [body, toggle];
}
const sameQuestion = (a: Question, b: Question) => a.question === b.question && a.section === b.section && a.multi === b.multi
  && a.kind === b.kind && a.input === b.input && JSON.stringify(a.options.slice().sort()) === JSON.stringify(b.options.slice().sort());
/** Drafts and answers that go stale (durations, current role) are kept to this job, never reused elsewhere. */
const scopeOf = (answer: Answer): Remember => answer.draft || answer.volatile ? "application" : "question";

function renderQuestions(context: PageContext, rows: QuestionRow[]) {
  questionRows = [];
  for (const row of rows) {
    const box = document.createElement("div"); box.className = "field question";
    const label = document.createElement("div"); label.className = "label"; label.textContent = row.question.question;
    const detail = document.createElement("div"); detail.className = "detail";
    const applied = row.outcome === APPLIED;
    const currentAnswer = (applied ? row.answer.answer : row.question.current).join(", ");
    const draft = !!row.answer.draft;
    if (row.answer.kind === "guess") {
      if (draft) {
        const chip = document.createElement("span"); chip.className = "draft"; chip.textContent = "Draft — check before submitting";
        const state = document.createElement("span"); state.textContent = applied ? ` · ${APPLIED}` : ` · ${row.outcome}`;
        detail.append(chip, state, ...preview(row.answer.answer[0] || ""));
      } else {
        const guess = document.createElement("span"); guess.textContent = `Aya’s guess: ${row.answer.answer.join(", ")}`
          + (applied ? ` · ${APPLIED} ` : ` · ${row.outcome} `); detail.append(guess);
      }
      const compatibility = document.createElement("span"); compatibility.className = "compatibility"; compatibility.textContent = "Aya’s guess — check";
      detail.append(compatibility, ...reasonLines(row.answer));
    } else if (currentAnswer) {
      const value = document.createElement("span"); value.textContent = currentAnswer; detail.append(value);
      sourceChip(detail, row.answer.kind === "fact" ? "fact" : row.answer.kind === "saved" ? "saved" : "your value");
      if (applied) { const done = document.createElement("span"); done.textContent = ` · ${APPLIED}`; detail.append(done); }
    } else if (row.answer.kind === "suggest" && row.answer.answer.length) {
      const suggestion = document.createElement("span");
      if (draft) {
        const chip = document.createElement("span"); chip.className = "draft"; chip.textContent = "Draft — check before submitting";
        suggestion.textContent = "Aya suggests a draft: ";
        detail.append(suggestion, chip, ...preview(row.answer.answer[0] || ""));
      } else {
        suggestion.textContent = `Aya suggests: ${row.answer.answer.join(", ")}`;
        detail.append(suggestion);
      }
      detail.append(...reasonLines(row.answer));
    } else {
      const hints: Record<string, string> = {
        evidence_missing: "Only you know this — Aya will remember your answer",
        options_unavailable: "Couldn’t read the options — open the dropdown and Fill again",
        draft_unsupported: "Aya couldn’t write this from your profile alone — write it yourself",
      };
      detail.textContent = hints[row.answer.reason || ""] || REASONS[row.answer.reason || ""] || "";
    }
    const editor = document.createElement("div"); editor.className = "answer-editor";
    const renderedRow = { node: box, group: (row.answer.kind === "guess" ? "Check these" : applied || row.question.current.length ? "Filled" : "Needs you") as Group };
    const actions: HTMLButtonElement[] = [];
    const saved = (text: string) => {
      renderedRow.group = "Filled";
      for (const action of actions) action.hidden = true;
      status(text, "ok"); renderGroups();
    };
    const applyAnswer = (answer: string[], remember: Remember = scopeOf(row.answer)) => exclusive(async () => {
      if (!bridge) return;
      if (!answer.length || answer.some((a) => !a.trim())) return status("Enter an answer first.");
      const freshContext = await send<PageContext>({ type: "job-context" });
      if (!sameJob(freshContext, context)) throw new Error("Application changed; press Fill again.");
      const fresh = await send<Question | null>({ type: "read-options", ref: row.question.ref });
      if (!fresh || !sameQuestion(fresh, row.question)) throw new Error("Question changed; press Fill again.");
      const expectedCurrent = row.outcome === APPLIED ? row.answer.answer : row.question.current;
      if (JSON.stringify(fresh.current.slice().sort()) !== JSON.stringify(expectedCurrent.slice().sort())) throw new Error("Selection changed; press Fill again.");
      const result = await send<ChoiceResult>({ type: "choose", question: fresh, answer, context });
      await bridge.audit([{ action: "answer", ref: fresh.ref, outcome: result.ok ? "filled" : "failed", reason: result.reason, ...answerAudit(row.answer) }]);
      if (!result.ok) return status(`Answer was not applied: ${REASONS[result.reason] || result.reason}`, "error");
      row.question = { ...fresh, current: answer };
      row.answer = { ...row.answer, answer };
      row.outcome = APPLIED;
      const appliedText = `${answer.length === 1 && answer[0].length > DRAFT_PREVIEW ? `${answer[0].slice(0, DRAFT_PREVIEW)}…` : answer.join(", ")} · ${APPLIED}`;
      detail.textContent = appliedText;
      try {
        const result = await bridge.saveAnswer(context, fresh, answer, remember);
        checkRun();
        if (!result.saved) throw new Error(result.reason === "no_job_identity" ? NO_JOB_IDENTITY : "Aya did not confirm the save");
        row.answer.kind = "saved"; row.answer.reason = "confirmed";
        const savedText = remember === "application" ? "Saved for this job" : result.applicable ? "Saved for this context" : "Saved; confirmation required next time";
        detail.textContent = appliedText;
        sourceChip(detail, savedText);
        saved(`${appliedText} · ${savedText}`);
      } catch (error) { status(`Applied and verified, but saving failed: ${(error as Error).message}`, "error"); }
    });
    /** "Looks good": save what the field holds now (the user may have edited the draft), for this job only. */
    const keepDraft = () => exclusive(async () => {
      if (!bridge) return;
      const freshContext = await send<PageContext>({ type: "job-context" });
      if (!sameJob(freshContext, context)) throw new Error("Application changed; press Fill again.");
      const fresh = await send<Question | null>({ type: "read-options", ref: row.question.ref });
      if (!fresh || !sameQuestion(fresh, row.question)) throw new Error("Question changed; press Fill again.");
      const value = fresh.current[0] || "";
      if (fresh.current.length !== 1 || !value.trim()) return status("The field is empty; write your answer on the page first.", "error");
      // The same cap Aya applies on save: the input type's cap, lowered by the field's own limit.
      const cap = Math.min(answerCap(fresh.input), fresh.maxLength ?? Infinity);
      if (value.length > cap) return status(`The field holds ${value.length} characters; Aya can save at most ${cap} here. Shorten it on the page.`, "error");
      const result = await bridge.saveAnswer(context, fresh, [value], "application");
      checkRun();
      await bridge.audit([{ action: "answer", ref: fresh.ref, outcome: result.saved ? "filled" : "failed", reason: result.saved ? "verified" : "none", ...answerAudit(row.answer) }]);
      if (!result.saved) return status(result.reason === "no_job_identity" ? NO_JOB_IDENTITY : "Aya did not confirm the save", "error");
      row.question = { ...fresh };
      row.answer = { ...row.answer, answer: [value], kind: "saved", reason: "confirmed" };
      row.outcome = APPLIED;
      detail.replaceChildren(line("draft-text", value.length > DRAFT_PREVIEW ? `${value.slice(0, DRAFT_PREVIEW)}…` : value));
      sourceChip(detail, "Saved for this job");
      saved("Draft saved for this job.");
    });
    if (row.question.kind === "text") {
      const long = row.question.input === "textarea";
      const input = document.createElement(long ? "textarea" : "input") as HTMLInputElement | HTMLTextAreaElement;
      if (!long) (input as HTMLInputElement).type = row.question.input || "text";
      input.maxLength = row.question.maxLength ?? answerCap(row.question.input);
      input.setAttribute("aria-label", "Your answer"); input.value = row.answer.answer[0] || row.question.current[0] || "";
      const counter = document.createElement("span"); counter.className = "counter";
      const count = () => { counter.textContent = `${input.value.length}/${input.maxLength}`; };
      input.addEventListener("input", count); count();
      const button = document.createElement("button"); button.textContent = "Apply and save";
      button.addEventListener("click", () => applyAnswer([input.value])); editor.append(input, counter, button);
    } else {
      const chosen = new Set(row.answer.answer);
      if (!row.question.multi && row.question.options.length > 8) {
        // Long lists (provinces, districts…) read better as a dropdown than as a wall of buttons.
        const select = document.createElement("select"); select.setAttribute("aria-label", "Your answer");
        select.append(new Option("Choose…", ""), ...row.question.options.map((option) => new Option(option, option, false, chosen.has(option))));
        select.addEventListener("change", () => { if (select.value) applyAnswer([select.value]); });
        editor.append(select);
      } else for (const option of row.question.options) {
        const button = document.createElement("button"); button.textContent = option;
        if (chosen.has(option)) { button.setAttribute("aria-pressed", "true"); button.classList.add("selected"); }
        if (row.question.multi) {
          button.setAttribute("aria-pressed", String(chosen.has(option)));
          button.addEventListener("click", () => {
            if (chosen.has(option)) chosen.delete(option); else chosen.add(option);
            button.setAttribute("aria-pressed", String(chosen.has(option)));
          });
        } else button.addEventListener("click", () => applyAnswer([option]));
        editor.append(button);
      }
      if (row.question.multi) {
        const button = document.createElement("button"); button.textContent = "Apply and save";
        button.addEventListener("click", () => applyAnswer([...chosen])); editor.append(button);
      }
    }
    let changeControl: HTMLButtonElement | null = null;
    // Answered rows (guesses, filled values) keep their controls folded behind Change.
    if (row.answer.kind === "guess" || renderedRow.group === "Filled") {
      editor.hidden = true;
      const change = document.createElement("button"); change.textContent = "Change";
      change.addEventListener("click", () => { editor.hidden = !editor.hidden; }); changeControl = change;
    }
    box.append(label, detail);
    if (row.answer.kind === "guess" && !draft && applied) {
      const confirm = document.createElement("button"); confirm.textContent = "Correct — save";
      confirm.addEventListener("click", () => applyAnswer(row.answer.answer));
      actions.push(confirm);
    } else if (row.answer.kind === "guess" && draft && applied) {
      const keep = document.createElement("button"); keep.textContent = "Looks good — save for this job";
      keep.addEventListener("click", keepDraft);
      actions.push(keep);
    } else if (row.answer.kind === "suggest" && row.answer.answer.length && renderedRow.group === "Needs you") {
      const apply = document.createElement("button"); apply.textContent = "Apply";
      apply.addEventListener("click", () => applyAnswer(row.answer.answer));
      actions.push(apply);
    }
    box.append(...actions);
    if (changeControl) box.append(changeControl);
    box.append(editor); questionRows.push(renderedRow);
  }
  renderGroups();
}

/** One page action at a time: two runs clicking the same widgets fight each other and both stall. */
let busy = false;
async function exclusive(task: () => Promise<unknown>): Promise<void> {
  if (busy) return status("Aya is still working on this page. Wait, or press Cancel.", "info");
  busy = true;
  document.body.classList.add("busy");
  $("cancel").hidden = false;
  $("progress").hidden = false;
  $("progress-label").textContent = "Working…";
  for (const id of ["fill-all", "apply-sections", "capture-now", "capture-delay"]) ($(id) as HTMLButtonElement).disabled = true;
  try {
    const tabId = await targetTab();
    let ping = await chrome.tabs.sendMessage(tabId, { type: "ping" }).catch(() => null);
    if (!ping?.documentId) {
      await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
      ping = await chrome.tabs.sendMessage(tabId, { type: "ping" });
    }
    activeRun = { tabId, documentId: ping.documentId, run: crypto.randomUUID(), stopped: false };
    await send({ type: "begin-run", run: activeRun.run });
    await task();
  } catch (error) {
    const message = String((error as Error).message || error);
    if (activeRun?.stopped) {
      flatRows = []; questionRows = []; phaseRows = []; questionFields.clear();
      sectionStatus = ""; fieldStatus = "";
      $("questions").replaceChildren(); $("sections").replaceChildren();
    }
    status(message, "error");
  } finally {
    activeRun = null;
    busy = false;
    document.body.classList.remove("busy");
    $("cancel").hidden = true;
    for (const id of ["fill-all", "apply-sections", "capture-now", "capture-delay"]) ($(id) as HTMLButtonElement).disabled = false;
    $("progress").hidden = true;
  }
}

$("cv").addEventListener("change", () => { userCV = ($("cv") as HTMLSelectElement).value; });
$("save").addEventListener("click", async () => {
  await saveSettings({ backend: ($("backend") as HTMLInputElement).value, token: ($("token") as HTMLInputElement).value });
  await connect();
});
$("fill-all").addEventListener("click", () => exclusive(async () => {
  flatOutcomes.clear(); flatRows = []; questionRows = []; questionFields.clear(); phaseRows = []; fieldStatus = ""; sectionStatus = "";
  $("questions").replaceChildren();
  status("Filling fields…");
  const seenFields = new Set<string>(), seenQuestions = new Set<string>();
  const rows: QuestionRow[] = [];
  for (let pass = 0; pass < 3; pass++) {
    checkRun();
    const current = await doScan();
    const fresh = current.fields.filter((field) => !field.disabled && !seenFields.has(field.ref));
    for (const field of fresh) seenFields.add(field.ref);
    let changed = await run(fresh);
    if (pass === 0) changed = await runSections() || changed;
    $("progress").hidden = false;
    $("progress-label").textContent = "Answering questions…";
    changed = await runQuestions(seenQuestions, rows) || changed;
    if (!changed) break;
  }
}));
$("apply-sections").addEventListener("click", () => exclusive(runSections));
$("cancel").addEventListener("click", () => {
  const run = activeRun;
  if (!run) return;
  run.stopped = true;
  chrome.tabs.sendMessage(run.tabId, { type: "cancel", documentId: run.documentId }).catch(() => undefined);
  status("Cancelled. Review the values already applied.");
});
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (activeRun?.tabId === tabId && (change.status === "loading" || change.url)) activeRun.stopped = true;
});

async function capture(delay: number) {
  if (!bridge) return status("Pair with Aya first.", "error");
  const before = await send<Snapshot>({ type: "capture-page" });
  if (delay) {
    status("Capturing in three seconds…");
    for (let elapsed = 0; elapsed < delay; elapsed += 50) {
      await new Promise((resolve) => setTimeout(resolve, 50)); checkRun();
    }
  }
  const capture = await send<Snapshot>({ type: "capture-page" });
  if (capture.url !== before.url) throw new Error("Page changed; capture cancelled.");
  const result = await bridge.snapshot(capture); checkRun();
  status(`Saved private page: ${result.path}`, "ok");
}
$("capture-now").addEventListener("click", () => exclusive(() => capture(0)));
$("capture-delay").addEventListener("click", () => exclusive(() => capture(3000)));
connect();
