/**
 * Side panel: pair with Aya, scan the current page, fill one field or the whole form, upload a CV.
 * Page text (labels, options) is untrusted: it is only ever written with textContent.
 */

import { Bridge, DocumentInfo, loadSettings, saveSettings } from "./bridge";
import type { ActionResult, Field, Scan } from "./form/types";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const FILE_KEYS = new Set(["resume", "cover_letter"]);

let bridge: Bridge | null = null;
let scan: Scan | null = null;
let values: Record<string, string> = {};
let documents: DocumentInfo[] = [];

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
  await chrome.scripting.executeScript({ target: { tabId }, files: ["content.js"] });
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
      button.addEventListener("click", () => run([field]));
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
  return scan;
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

$("save").addEventListener("click", async () => {
  await saveSettings({ backend: ($("backend") as HTMLInputElement).value, token: ($("token") as HTMLInputElement).value });
  await connect();
});
$("scan").addEventListener("click", () => doScan().catch((error) => status(String(error.message || error), "error")));
$("fill-all").addEventListener("click", async () => {
  try {
    const current = await doScan();
    await run(current.fields);
  } catch (error) {
    status(String((error as Error).message || error), "error");
  }
});

connect();
