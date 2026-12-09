/** Perception, form mode: the visible fields of the page, addressed by stable refs. */

import { classContext, clean, groupLabel, labelOf, sectionOf, stripFileNames, textOf, titleNear, visible } from "./dom";
import { resolveForm } from "./resolve";
import type { Field, Frame, Kind, Option, Owner, Scan } from "./types";
import { COMBOS, comboRoot, widgetAnnouncementNodes } from "./widgets";

type Control = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const SKIP_TYPES = new Set(["hidden", "password", "submit", "button", "reset", "image", "search", "range", "color"]);

export class Registry {
  private nextRef = 1;
  private refOf = new WeakMap<Element, string>();
  readonly targets = new Map<string, Control[]>();
  /** Value Aya wrote into a control; anything else there belongs to the user. */
  readonly written = new WeakMap<Element, string>();
  stateVersion = 0;
  private lastRefs = new Set<string>();

  ref(element: Element): string {
    let ref = this.refOf.get(element);
    if (!ref) {
      ref = `f${this.nextRef++}`;
      this.refOf.set(element, ref);
    }
    return ref;
  }

  scan(root: Document = document): Scan {
    this.targets.clear();
    const fields: Field[] = [];
    const groups = new Map<string, HTMLInputElement[]>();
    const controls = Array.from(root.querySelectorAll<Control>("input, select, textarea"));
    for (const control of controls) {
      const input = control as HTMLInputElement;
      const type = control.tagName === "INPUT" ? (input.type || "text").toLowerCase() : control.tagName.toLowerCase();
      if (SKIP_TYPES.has(type) || !visible(control)) continue;
      if (type === "radio" || type === "checkbox") {
        const key = `${type}:${input.form ? this.ref(input.form) : "document"}:${input.name || this.ref(control)}`;
        const list = groups.get(key) || [];
        if (!list.length) fields.push(this.placeholderFor(key));
        list.push(input);
        groups.set(key, list);
        continue;
      }
      fields.push(this.describe(control, type));
    }
    for (let i = 0; i < fields.length; i++) {
      const pending = fields[i] as Field & { groupKey?: string };
      if (pending.groupKey) fields[i] = this.describeGroup(groups.get(pending.groupKey)!);
    }
    resolveForm(fields);
    const refs = new Set(fields.map((field) => field.ref));
    const changes = {
      added: [...refs].filter((ref) => !this.lastRefs.has(ref)),
      removed: [...this.lastRefs].filter((ref) => !refs.has(ref)),
      errors: fields.filter((field) => field.error).map((field) => ({ ref: field.ref, message: field.error! })),
    };
    this.lastRefs = refs;
    return { url: location.href, title: document.title, stateVersion: this.stateVersion, fields, frames: frames(), changes };
  }

  private placeholderFor(groupKey: string): Field {
    return { groupKey } as unknown as Field;
  }

  private describe(control: Control, type: string): Field {
    const ref = this.ref(control);
    this.targets.set(ref, [control]);
    const kind: Kind = control.tagName === "SELECT" ? "select" : control.tagName === "TEXTAREA" ? "textarea"
      : (["email", "tel", "url", "number", "date", "file"].includes(type) ? type : "text") as Kind;
    const field: Field = {
      ref, kind, label: labelOf(control), name: control.getAttribute("name") || "", id: control.id || "",
      autocomplete: control.getAttribute("autocomplete") || "", placeholder: control.getAttribute("placeholder") || "",
      required: control.required || control.getAttribute("aria-required") === "true", disabled: control.disabled,
      section: sectionOf(control), owner: this.owner(control), value: preview(control), key: null,
    };
    if (control instanceof HTMLSelectElement) field.options = selectOptions(control);
    if (kind === "file") {
      field.accept = control.getAttribute("accept") || "";
      // A file input's label is often a button ("Attach"); the heading or text around it says what to attach.
      if (!/resume|cv|cover|letter|이력서|ho so/i.test(field.label)) field.label = clean(`${field.label} ${nearbyGroupText(control)}`);
      field.label = stripFileNames(field.label);       // an already uploaded "Old_CV.pdf" is not a label
      if (!field.section) field.section = titleNear(control);
      field.context = classContext(control);
    }
    const error = errorOf(control);
    if (error) field.error = error;
    return field;
  }

  private describeGroup(inputs: HTMLInputElement[]): Field {
    const ref = this.ref(inputs[0]);
    this.targets.set(ref, inputs);
    const single = inputs.length === 1 && inputs[0].type === "checkbox";
    const first = inputs[0];
    const options: Option[] = inputs.map((input) => ({ value: input.value, label: labelOf(input) }));
    const field: Field = {
      ref, kind: single ? "checkbox" : first.type === "radio" ? "radio" : "checkbox-group",
      label: single ? labelOf(first) : groupLabel(inputs) || labelOf(first), name: first.name, id: first.id,
      autocomplete: "", placeholder: "", required: inputs.some((input) => input.required), disabled: inputs.every((input) => input.disabled),
      section: sectionOf(first), options: single ? undefined : options, owner: this.owner(first, inputs),
      value: inputs.filter((input) => input.checked).map((input) => labelOf(input) || input.value).join(", "), key: null,
    };
    const error = errorOf(first);
    if (error) field.error = error;
    return field;
  }

  owner(control: Control, group?: HTMLInputElement[]): Owner {
    if (group) {
      const checked = group.filter((input) => input.checked);
      if (!checked.length) return "empty";
      return checked.every((input) => this.written.get(input) === "checked") ? "aya" : "user";
    }
    if (control instanceof HTMLInputElement && control.type === "file") {
      if (!control.files?.length) return "empty";
      return this.written.get(control) === control.files[0].name ? "aya" : "user";
    }
    if (control instanceof HTMLSelectElement && selectIsEmpty(control)) return "empty";
    if (!(control instanceof HTMLSelectElement) && !control.value) return "empty";
    return this.written.get(control) === control.value ? "aya" : "user";
  }
}

export function selectOptions(select: HTMLSelectElement): Option[] {
  return Array.from(select.options).slice(0, 300).map((option) => ({ value: option.value, label: clean(option.text) }));
}

export function selectIsEmpty(select: HTMLSelectElement): boolean {
  const option = select.options[select.selectedIndex];
  if (!option) return true;
  return option.value === "" || (select.selectedIndex === 0 && /select|choose|chon|선택|^-+$|^$/i.test(option.text.trim()));
}

function preview(control: Control): string {
  if (control instanceof HTMLInputElement && control.type === "file") return control.files?.[0]?.name || "";
  if (control instanceof HTMLSelectElement) return selectIsEmpty(control) ? "" : clean(control.options[control.selectedIndex].text);
  return control.value.slice(0, 80);
}

export function errorOf(control: Element): string {
  const parts: string[] = [];
  if (control.getAttribute("aria-invalid") === "true") {
    for (const attr of ["aria-errormessage", "aria-describedby"]) {
      const ids = control.getAttribute(attr);
      if (ids) parts.push(ids.split(/\s+/).map((id) => textOf(document.getElementById(id))).join(" "));
    }
    if (!parts.join("").trim()) parts.push("invalid");
  }
  return clean(parts.join(" "));
}

function nearbyGroupText(control: Element): string {
  let box = control.parentElement;
  for (let depth = 0; box && depth < 8; depth++, box = box.parentElement) {
    if (box.tagName === "FORM" || box === document.body) break;
    // Upload blocks can also contain a disabled picker of existing files. Its placeholder is
    // not a label. Stop before a neighboring editable field or another upload input.
    if (Array.from(box.querySelectorAll<HTMLInputElement>("input, select, textarea"))
      .some((other) => other !== control && !(other.disabled && other.getAttribute("role") === "combobox"))) break;
    const widgets = Array.from(box.querySelectorAll<HTMLElement>(COMBOS)).map((combo) => comboRoot(combo));
    const text = stripFileNames(textOf(box, [...widgetAnnouncementNodes(), ...widgets]));
    if (text && text.length <= 120) return text;
  }
  return "";
}

function frames(): Frame[] {
  return Array.from(document.querySelectorAll("iframe")).filter((frame) => visible(frame)).map((frame) => {
    let crossOrigin = true;
    try {
      crossOrigin = !frame.contentDocument;
    } catch {
      crossOrigin = true;
    }
    return { src: frame.src, crossOrigin };
  });
}
