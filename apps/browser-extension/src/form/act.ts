/**
 * Actions with preconditions and postconditions.
 *
 * Precondition: the ref still points at a connected, visible, enabled control whose value is empty or
 * was written by Aya. A value the user typed is never overwritten.
 * Postcondition: the value is read back after the page's own handlers ran, and any validation message
 * is captured.
 */

import { errorOf, Registry, selectIsEmpty } from "./scan";
import { labelOf, visible } from "./dom";
import type { ActionResult, FillAction } from "./types";

type Control = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const COUNTRY_ALIASES = new Map([
  ["south korea", ["korea, republic of", "republic of korea", "korea (south)", "korea", "대한민국", "han quoc"]],
  ["vietnam", ["viet nam", "vietnam", "socialist republic of vietnam", "베트남"]],
  ["united states", ["united states of america", "usa", "us"]],
]);

const PLACE_WORDS = "thanh pho|municipality|prefecture|province|region|state|city|tp|tinh|quan|huyen";
const PLACE_PREFIX = new RegExp(`^(?:(?:${PLACE_WORDS})(?: |$)|(?:특별시|광역시|시|도) )`);
const PLACE_SUFFIX = new RegExp(`(?:(?:^| )(?:${PLACE_WORDS})|특별시|광역시|시|도)$`);
const YES = new Set(["yes", "y", "true", "co", "예", "네"]);
const NO = new Set(["no", "n", "false", "khong", "아니요"]);

function normalizeOption(label: string): string {
  // Match career/geography.py's punctuation and accent folding for option labels.
  return label.normalize("NFKD").toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ")
    .replace(/\p{M}/gu, "").normalize("NFC").replace(/[^\p{L}\p{N}_]+/gu, " ").trim();
}

function compact(label: string): string {
  return label.replace(/đ/g, "d").replace(/[^\p{L}\p{N}]/gu, "");
}

function place(label: string): string {
  label = label.replace(/[ _]+/g, " ").trim();
  while (label) {
    const stripped = label.replace(PLACE_PREFIX, "").replace(PLACE_SUFFIX, "").trim();
    if (stripped === label) break;
    label = stripped;
  }
  return compact(label);
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

function setNativeValue(control: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, value: string): void {
  // Frameworks (React) track the value through the prototype setter; going through it makes them see the change.
  const proto = control instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
    : control instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(control, value);
}

function fire(control: Element, ...types: string[]): void {
  for (const type of types) {
    control.dispatchEvent(type === "input" ? new InputEvent("input", { bubbles: true, inputType: "insertText" }) : new Event(type, { bubbles: true }));
  }
}

export function matchOption(options: { value: string; label: string }[], wanted: string): number {
  const target = normalizeOption(wanted);
  if (!compact(target)) return -1;
  const labels = options.map((option, index) => ({
    index, label: normalizeOption(option.label), value: normalizeOption(option.value),
  }));
  const exact = labels.filter(({ label, value }) => label === target || value === target);
  if (exact.length) return exact.length === 1 ? exact[0].index : -1;
  const names = new Set((COUNTRY_ALIASES.get(target) || []).map(normalizeOption));
  const aliases = labels.filter(({ label, value }) => names.has(label) || names.has(value));
  if (aliases.length) return aliases.length === 1 ? aliases[0].index : -1;
  for (const transform of [compact, place]) {
    const key = transform(target);
    if (!key) continue;
    const matches = labels.filter(({ label }) => transform(label) === key);
    if (matches.length) return matches.length === 1 ? matches[0].index : -1;
  }
  const polarity = YES.has(target) ? YES : NO.has(target) ? NO : null;
  if (polarity) {
    const matches = labels.filter(({ label }) => polarity.has(label.split(/[ _]/, 1)[0]));
    if (matches.length) return matches.length === 1 ? matches[0].index : -1;
  }
  const loose = labels.filter(({ label }) => [...label].length >= 4 && (label.includes(target) || target.includes(label)));
  return loose.length === 1 ? loose[0].index : -1;
}

export class Actor {
  constructor(private registry: Registry) {}

  private precondition(ref: string, inspectUserValue = false): { controls: Control[]; label: string } | string {
    const controls = this.registry.targets.get(ref);
    if (!controls?.length) return "stale_ref";
    if (!controls.every((control) => control.isConnected)) return "stale_ref";
    if (!controls.some((control) => visible(control))) return "not_visible";
    if (controls.every((control) => control.disabled || (control as HTMLInputElement).readOnly)) return "disabled";
    const owner = this.registry.owner(controls[0], controls.length > 1 || ["radio", "checkbox"].includes((controls[0] as HTMLInputElement).type) ? controls as HTMLInputElement[] : undefined);
    if (owner === "user" && !inspectUserValue) return "user_value";
    return { controls, label: labelOf(controls[0]) };
  }

  async fill(action: FillAction): Promise<ActionResult> {
    const base = { ref: action.ref, key: action.key, label: "" };
    const ready = this.precondition(action.ref, true);
    if (typeof ready === "string") return { ...base, action: "fill", outcome: "skipped", reason: ready };
    base.label = ready.label;
    if (!action.value) return { ...base, action: "fill", outcome: "skipped", reason: "no_value" };
    const control = ready.controls[0];
    const group = ready.controls.length > 1 || ["radio", "checkbox"].includes((control as HTMLInputElement).type)
      ? ready.controls as HTMLInputElement[] : undefined;
    // Compare the live value, never the truncated scan preview. An equal user value needs no
    // events or ownership claim; a subsequent different value must still be protected.
    const index = control instanceof HTMLSelectElement
      ? matchOption(Array.from(control.options).map((o) => ({ value: o.value, label: o.text })), action.value) : -1;
    const alreadySet = control instanceof HTMLSelectElement ? index >= 0 && control.selectedIndex === index && control.selectedOptions.length === 1 && !selectIsEmpty(control)
      : !group && !["file", "checkbox", "radio"].includes((control as HTMLInputElement).type) && control.value === action.value;
    if (alreadySet) return this.after(control, { ...base, action: "fill", outcome: "filled", reason: "already_set" });
    if (this.registry.owner(control, group) === "user") return { ...base, action: "fill", outcome: "skipped", reason: "user_value" };
    if (control instanceof HTMLSelectElement) return this.select(control, action.value, base);
    const input = control as HTMLInputElement;
    if (input.type === "radio") return this.radio(ready.controls as HTMLInputElement[], action.value, base);
    if (input.type === "checkbox" || input.type === "file") return { ...base, action: "fill", outcome: "skipped", reason: "unsupported" };

    input.focus();
    setNativeValue(input, action.value);
    fire(input, "input", "change");
    input.blur();
    await tick();
    if (input.value !== action.value) return { ...base, action: "fill", outcome: "failed", reason: "readback_mismatch" };
    this.registry.written.set(input, input.value);
    return this.after(input, { ...base, action: "fill", outcome: "filled" });
  }

  private async select(select: HTMLSelectElement, value: string, base: { ref: string; key?: string; label: string }): Promise<ActionResult> {
    const options = Array.from(select.options).map((option) => ({ value: option.value, label: option.text }));
    const index = matchOption(options, value);
    if (index < 0) return { ...base, action: "select", outcome: "skipped", reason: "no_matching_option" };
    setNativeValue(select, select.options[index].value);
    select.selectedIndex = index;
    fire(select, "input", "change");
    await tick();
    if (select.selectedIndex !== index || selectIsEmpty(select)) return { ...base, action: "select", outcome: "failed", reason: "readback_mismatch" };
    this.registry.written.set(select, select.value);
    return this.after(select, { ...base, action: "select", outcome: "filled" });
  }

  private async radio(inputs: HTMLInputElement[], value: string, base: { ref: string; key?: string; label: string }): Promise<ActionResult> {
    const index = matchOption(inputs.map((input) => ({ value: input.value, label: labelOf(input) })), value);
    if (index < 0) return { ...base, action: "check", outcome: "skipped", reason: "no_matching_option" };
    inputs[index].click();
    await tick();
    if (!inputs[index].checked) return { ...base, action: "check", outcome: "failed", reason: "readback_mismatch" };
    this.registry.written.set(inputs[index], "checked");
    return this.after(inputs[index], { ...base, action: "check", outcome: "filled" });
  }

  async upload(ref: string, data: Uint8Array, filename: string, mime: string): Promise<ActionResult> {
    const base = { ref, key: "resume", label: "" };
    const ready = this.precondition(ref);
    if (typeof ready === "string") return { ...base, action: "upload", outcome: "skipped", reason: ready };
    base.label = ready.label;
    const input = ready.controls[0] as HTMLInputElement;
    if (input.type !== "file") return { ...base, action: "upload", outcome: "skipped", reason: "not_a_file_input" };
    const accept = (input.getAttribute("accept") || "").toLowerCase();
    if (accept && !accept.split(",").some((item) => [".pdf", "application/pdf", "application/*", "*/*"].includes(item.trim()))) {
      return { ...base, action: "upload", outcome: "skipped", reason: "pdf_not_accepted" };
    }
    const transfer = new DataTransfer();
    transfer.items.add(new File([data as BlobPart], filename, { type: mime }));
    input.files = transfer.files;
    fire(input, "input", "change");
    await tick();
    const file = input.files?.[0];
    if (!file || file.name !== filename || file.size !== data.length) {
      return { ...base, action: "upload", outcome: "failed", reason: "readback_mismatch" };
    }
    this.registry.written.set(input, filename);
    return this.after(input, { ...base, action: "upload", outcome: "filled" });
  }

  private after(control: Element, result: ActionResult): ActionResult {
    const nativeMessage = (control as HTMLInputElement).validity && !(control as HTMLInputElement).validity.valid
      ? (control as HTMLInputElement).validationMessage : "";
    const error = errorOf(control) || nativeMessage;
    return error ? { ...result, error } : result;
  }
}
