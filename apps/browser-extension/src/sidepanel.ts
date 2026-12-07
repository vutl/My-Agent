/**
 * Side panel: pair with Aya, scan the current page, fill one field or the whole form, upload a CV.
 * Page text (labels, options) is untrusted: it is only ever written with textContent.
 */

import { Bridge, DocumentInfo, loadSettings, saveSettings } from "./bridge";
import type { ActionResult, Field, Scan } from "./form/types";
import type { Desired, ItemResult, Plan, PlanItem } from "./form/sections";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const FILE_KEYS = new Set(["resume", "cover_letter"]);

let bridge: Bridge | null = null;
let scan: Scan | null = null;
let values: Record<string, string> = {};
let documents: DocumentInfo[] = [];
let desired: Partial<Desired> | null = null;
let sectionPlan: Plan | null = null;
const confirmedIds = new Set<string>();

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

async function send<T>(message: unknown): Promise<T> {
  const tabId = await targetTab();
  // Inject only when no live copy answers. A copy left from before the extension was reloaded is
  // orphaned (it no longer hears Aya), so the fresh copy must install even though the page has one.
  const alive = await chrome.tabs.sendMessage(tabId, { type: "ping" }).then((reply) => reply?.ok === true, () => false);
  if (!alive) await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
  const reply = await chrome.tabs.sendMessage(tabId, message);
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
  select.value = preferred;
}

function stateOf(field: Field): "todo" | "done" | "error" {
  if (field.error) return "error";
  return field.owner === "empty" ? "todo" : "done";
}

function render() {
  const list = $("fields");
  list.replaceChildren();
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
    list.append(row);
  }
}

async function doScan(): Promise<Scan> {
  scan = await send<Scan>({ type: "scan" });
  renderDocuments(`${scan.title} ${scan.url}`);
  const keys = [...new Set(scan.fields.map((field) => field.key).filter((key): key is string => !!key && !FILE_KEYS.has(key)))];
  values = bridge ? await bridge.values(keys) : {};
  render();
  await highlight();
  if (bridge) {
    desired ??= await bridge.entries();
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
  no_present_option: "this form has no 'Present': pick the expected graduation date",
  page_value: "the page already has a value; tick the item to replace it",
  no_matching_option: "no matching option in the list; pick it yourself",
};

async function runSections() {
  if (!bridge || !desired || !sectionPlan?.adapter) return;
  const ids = sectionPlan.items.filter((item) => (item.auto && item.action !== "ok") || confirmedIds.has(item.id)).map((item) => item.id);
  if (!ids.length) return;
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
  const failed = results.filter((result) => result.outcome === "failed" || result.outcome === "partial");
  confirmedIds.clear();
  const why = (field: { field: string; reason?: string }) => REASONS[field.reason || ""] || `${field.field} ${field.reason}`;
  status(`Sections: ${results.filter((r) => r.outcome === "done").length} of ${results.length} done.` +
    (failed.length ? ` Check: ${failed.map((r) => `${byId.get(r.id)?.label} (${r.fields.filter((f) => !f.ok).map(why).join(", ")})`).join("; ")}` : ""),
    failed.length ? "info" : "ok");
  await doScan();
}

async function highlight() {
  if (!scan) return;
  // Orange: still empty. Green: filled. Red: the page reports an error.
  await send({ type: "highlight", refs: scan.fields.map((field) => ({ ref: field.ref, state: stateOf(field) })) });
}

async function run(fields: Field[]) {
  if (!bridge) return status("Pair with Aya first.", "error");
  // Fields the user already filled are reported, not sent: the content script would refuse them anyway.
  const results: ActionResult[] = fields.filter((field) => field.key && field.owner === "user")
    .map((field) => ({ ref: field.ref, key: field.key!, label: field.label, action: field.key === "resume" ? "upload" : "fill",
      outcome: "skipped", reason: "user_value" }));
  const fills = fields.filter((field) => field.key && !FILE_KEYS.has(field.key) && values[field.key] && field.owner !== "user")
    .map((field) => ({ ref: field.ref, key: field.key!, value: values[field.key!] }));
  if (fills.length) results.push(...(await send<{ results: ActionResult[] }>({ type: "fill", actions: fills })).results);
  const resumeField = fields.find((field) => field.key === "resume" && field.owner !== "user");
  let sha256 = "";
  const documentId = ($("cv") as HTMLSelectElement).value;
  if (resumeField && documentId) {
    const file = await bridge.document(documentId);
    sha256 = file.sha256;
    const reply = await send<{ results: ActionResult[] }>({
      type: "upload", ref: resumeField.ref, data: file.data, filename: file.filename, mime: "application/pdf",
    });
    results.push(...reply.results);
  }
  const url = scan?.url || "";
  await bridge.audit(results.map((result) => ({
    action: result.action, url, ref: result.ref, key: result.key, label: result.label, outcome: result.outcome,
    reason: result.reason || result.error, document: result.action === "upload" ? documentId : undefined,
    sha256: result.action === "upload" ? sha256 : undefined,
  })));
  const filled = results.filter((result) => result.outcome === "filled").length;
  const skipped = results.filter((result) => result.outcome !== "filled");
  status(`Filled ${filled} of ${results.length}.` + (skipped.length ? ` Skipped: ${skipped.map((r) => `${r.label || r.key} (${r.reason})`).join(", ")}` : ""),
    skipped.length ? "info" : "ok");
  await doScan();
}

/** One page action at a time: two runs clicking the same widgets fight each other and both stall. */
let busy = false;
async function exclusive(task: () => Promise<unknown>): Promise<void> {
  if (busy) return status("Aya is still working on this page. Wait, or press Cancel.", "info");
  busy = true;
  document.body.classList.add("busy");
  for (const id of ["scan", "fill-all", "apply-sections"]) ($(id) as HTMLButtonElement).disabled = true;
  try {
    await task();
  } catch (error) {
    status(String((error as Error).message || error), "error");
  } finally {
    busy = false;
    document.body.classList.remove("busy");
    for (const id of ["scan", "fill-all", "apply-sections"]) ($(id) as HTMLButtonElement).disabled = false;
    $("progress").hidden = true;
  }
}

$("save").addEventListener("click", async () => {
  await saveSettings({ backend: ($("backend") as HTMLInputElement).value, token: ($("token") as HTMLInputElement).value });
  await connect();
});
$("scan").addEventListener("click", () => exclusive(doScan));
$("fill-all").addEventListener("click", () => exclusive(async () => {
  const current = await doScan();
  await run(current.fields);
  await runSections();
}));
$("apply-sections").addEventListener("click", () => exclusive(runSections));
$("cancel").addEventListener("click", () => send({ type: "cancel" }).catch(() => undefined));

connect();
