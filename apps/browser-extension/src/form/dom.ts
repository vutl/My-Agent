/** DOM helpers: visible text, visibility, label resolution, section context. Page text is data only. */
import { COMBOS, widgetAnnouncementNodes } from "./widgets";

const SKIP_TEXT = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SELECT", "OPTION", "TEXTAREA", "INPUT", "BUTTON"]);
const REQUIRED_MARK = /\s*(\*|✱|\(required\)|\(bắt buộc\)|\(필수\)|required)\s*$/i;

export function clean(text: string): string {
  let value = text.replace(/\s+/g, " ").trim();
  for (let i = 0; i < 3; i++) value = value.replace(REQUIRED_MARK, "").replace(/^\*\s*/, "").replace(/[:：]\s*$/, "").trim();
  return value.slice(0, 200);
}

/** Text of a node without the text of nested controls (option lists, typed values, buttons). */
export function textOf(node: Node | null, announcements = widgetAnnouncementNodes()): string {
  if (!node) return "";
  if (node.nodeType === Node.TEXT_NODE) return node.textContent || "";
  if (node.nodeType !== Node.ELEMENT_NODE) return "";
  const element = node as Element;
  if (announcements.some((announcement) => announcement.contains(element))) return "";
  if (SKIP_TEXT.has(element.tagName) || element.getAttribute("aria-hidden") === "true") return "";
  // Hidden hints inside a label ("No location found") are not part of what the user reads.
  if ((element as HTMLElement).hidden || (element.isConnected && getComputedStyle(element).display === "none")) return "";
  // Adjacent text nodes are one run of text (React renders `Q{n}.` as "Q", "2", "."): join them without a space.
  let out = "", previousText = false;
  for (const child of Array.from(element.childNodes)) {
    const isText = child.nodeType === Node.TEXT_NODE;
    out += (isText && previousText ? "" : " ") + textOf(child, announcements);
    previousText = isText;
  }
  return out;
}

export function rendered(element: Element): boolean {
  if (element.closest("[hidden], [aria-hidden='true'], [inert]")) return false;
  if (element.getClientRects().length === 0) return false;
  for (let node: Element | null = element; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (style.visibility === "hidden" || style.visibility === "collapse" || style.display === "none") return false;
  }
  return true;
}

/** Visible to the user. Text fields must also be on the page and not transparent (honeypots). */
export function visible(element: HTMLElement): boolean {
  const input = element as HTMLInputElement;
  const custom = input.type === "radio" || input.type === "checkbox" || input.type === "file";
  if (custom) {
    // Styled radios, checkboxes and upload buttons often hide the native input behind a visible label.
    if (element.closest("[hidden], [inert]")) return false;
    if (rendered(element) && sizeOk(element)) return true;
    if (Array.from(input.labels || []).some((label) => rendered(label))) return true;
    return input.type === "file" && !!element.parentElement && rendered(element.parentElement);
  }
  if (!rendered(element) || !sizeOk(element)) return false;
  for (let node: Element | null = element; node; node = node.parentElement) {
    if (parseFloat(getComputedStyle(node).opacity) === 0) return false;
  }
  const rect = element.getBoundingClientRect();
  if (rect.right + window.scrollX < 0 || rect.bottom + window.scrollY < 0) return false;
  return true;
}

function sizeOk(element: Element): boolean {
  const rect = element.getBoundingClientRect();
  return rect.width >= 2 && rect.height >= 2;
}

function byIds(ids: string | null): string {
  if (!ids) return "";
  return ids.split(/\s+/).map((id) => textOf(document.getElementById(id))).join(" ");
}

/** Label of one control: aria-labelledby, aria-label, <label>, placeholder, title, nearby text. */
export function labelOf(element: HTMLElement): string {
  const candidates = [
    byIds(element.getAttribute("aria-labelledby")),
    element.getAttribute("aria-label") || "",
    Array.from((element as HTMLInputElement).labels || []).map((label) => textOf(label)).join(" "),
  ];
  for (const candidate of candidates) {
    const value = clean(candidate);
    if (value) return value;
  }
  const near = nearbyText(element);
  if (near) return near;
  return clean(element.getAttribute("placeholder") || element.getAttribute("title") || "");
}

/** Closest short text before the control, through nested field wrappers. */
export function nearbyText(element: Element): string {
  let node: Element | null = element;
  for (let depth = 0; node && depth < 5; depth++, node = node.parentElement) {
    // Do not borrow a preceding field's label once a wrapper contains other controls.
    if (node !== element && Array.from(node.querySelectorAll(`input, select, textarea, ${COMBOS}`))
      .some((control) => control !== element && !element.contains(control))) break;
    if (node.tagName === "FORM" || node === document.body) break;
    for (let sibling = node.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
      if (sibling.matches(`input, select, textarea, ${COMBOS}`) || sibling.querySelector(`input, select, textarea, ${COMBOS}`)) break;
      const value = clean(textOf(sibling));
      if (value && value.length <= 120) return value;
      if (value) break;
    }
  }
  return "";
}

/** Keep the complete question; only an anchored question number is presentation. */
export function questionText(value: string): string {
  return value.replace(/\s+/g, " ").trim().replace(/^(?:Q(?:uestion)?\s*)?\d+\s*[.)：:]\s*/i, "").replace(/\s*[:：]$/, "").trim().slice(0, 4000);
}

export function optionLabel(element: Element): string {
  const input = element as HTMLInputElement;
  const labels = Array.from(input.labels || []);
  return (byIds(element.getAttribute("aria-labelledby")) || element.getAttribute("aria-label") || (labels.length ? labels.map((label) => textOf(label)).join(" ")
    : element.getAttribute("title") || element.querySelector("[title]")?.getAttribute("title")
      || element.querySelector(".ud__select__list__item__content")?.textContent || element.textContent || ""))
    .replace(/\s+/g, " ").trim();
}

/** Resolve a whole question separately from its option labels, including unassociated labels. */
export function questionLabel(controls: HTMLElement[], anchor = controls[0]): string {
  const announcements = widgetAnnouncementNodes();
  const announcement = (node: Element) => announcements.some((owned) => owned.contains(node));
  const labelText = (node: Element | null): string => !node || announcement(node) ? "" : node.getAttribute("title")
    || Array.from(node.querySelectorAll("[title]")).find((child) => !announcement(child))?.getAttribute("title") || textOf(node, announcements);
  const isGroup = controls.some((c) => /^(radio|checkbox)$/.test((c as HTMLInputElement).type));
  const ids = isGroup ? null : anchor.getAttribute("aria-labelledby");
  const explicit = (ids ? ids.split(/\s+/).map((id) => labelText(document.getElementById(id))).join(" ") : "") || (!isGroup && anchor.getAttribute("aria-label"));
  if (explicit) return questionText(explicit);
  if (!isGroup) {
    const associated = Array.from((anchor as HTMLInputElement).labels || []).map(labelText).join(" ");
    if (associated) return questionText(associated);
  }
  let box: Element | null = anchor;
  while (box && !controls.every((c) => box!.contains(c))) box = box.parentElement;
  for (let depth = 0; box && depth < 12; depth++, box = box.parentElement) {
    // Stop as soon as this ancestor includes a neighboring question's controls. Inputs inside the
    // anchor (a custom picker) are part of this question, including its hidden form value.
    const other = Array.from(box.querySelectorAll(`input, select, textarea, ${COMBOS}`))
      .some((c) => !controls.some((own) => own === c || own.contains(c)) && !anchor.contains(c));
    if (other) break;
    const legend = box.tagName === "FIELDSET" ? box.querySelector(":scope > legend") : null;
    if (legend) return questionText(labelText(legend));
    const named = box.getAttribute("aria-label") || byIds(box.getAttribute("aria-labelledby"));
    if (named && /^(group|radiogroup)$/.test(box.getAttribute("role") || "")) return questionText(named);
    const labels = Array.from(box.querySelectorAll("legend, label, [class*='-label'], [class*='__label'], [role='heading'], p, h1, h2, h3, h4, h5, h6, [data-question]"))
      .filter((label) => !announcement(label) && rendered(label) && !anchor.contains(label) && !label.querySelector(`input, select, textarea, ${COMBOS}`)
        && !(label instanceof HTMLLabelElement && label.control)
        && !!(label.compareDocumentPosition(anchor) & Node.DOCUMENT_POSITION_FOLLOWING));
    const label = labels.filter((candidate) => !labels.some((outer) => outer !== candidate && outer.contains(candidate))).at(-1);
    const value = questionText(labelText(label || null));
    if (value) return value;
    let branch: Element = anchor;
    while (branch.parentElement && branch.parentElement !== box && box.contains(branch)) branch = branch.parentElement;
    if (branch.parentElement === box) {
      for (let previous = branch.previousElementSibling; previous; previous = previous.previousElementSibling) {
        if (previous.matches(`input, select, textarea, ${COMBOS}`) || previous.querySelector(`input, select, textarea, ${COMBOS}`)) break;
        if (previous instanceof HTMLLabelElement && previous.control) continue;
        if (!rendered(previous)) continue;
        const nearby = questionText(labelText(previous));
        if (nearby) return nearby;
      }
    }
    if (box.tagName === "FORM" || box === document.body) break;
  }
  return isGroup ? controls.length === 1 ? questionText(optionLabel(anchor)) : "" : questionText(anchor.getAttribute("title") || labelOf(anchor));
}

export function groupLabel(inputs: HTMLInputElement[]): string {
  return questionLabel(inputs);
}

const TITLE_LIKE = "h1, h2, h3, h4, h5, h6, legend, [role='heading'], [class*='title' i], [class*='heading' i], [class*='section-text' i]";
const FILE_NAME = /\S+\.(pdf|docx?|pptx?|odt|rtf|txt|png|jpe?g)\b/gi;

/** Text without uploaded file names: "Tran-CV.pdf" says nothing about what a field wants. */
export function stripFileNames(text: string): string {
  return clean(text.replace(FILE_NAME, " "));
}

/**
 * Title of the block a control sits in when the page marks titles with classes instead of heading tags
 * (TikTok Careers: <div class="createFormSection-title"><p>Resume</p></div> beside the upload box).
 */
export function titleNear(element: Element, levels = 8): string {
  let node = element.parentElement;
  for (let level = 0; node && level < levels; level++, node = node.parentElement) {
    const titles = Array.from(node.querySelectorAll(TITLE_LIKE)).filter((title) => !title.contains(element)
      && title.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING && rendered(title));
    for (const title of titles.reverse()) {
      const text = stripFileNames(textOf(title));
      if (text && text.length <= 60) return text;
    }
    if (node.tagName === "FORM") break;
  }
  return "";
}

/** Class names of a control's nearest containers. */
export function classContext(element: Element, levels = 5): string {
  const names: string[] = [];
  let node = element.parentElement;
  for (let level = 0; node && level < levels && node.tagName !== "FORM"; level++, node = node.parentElement) {
    names.push(typeof node.className === "string" ? node.className : "");
  }
  return names.join(" ").replace(/__\w+/g, " ").replace(/[-_]/g, " ").trim();
}

/** Heading the control sits under (a legend counts only for controls inside its fieldset). */
export function sectionOf(element: Element): string {
  const scope = element.closest("form") || document.body;
  const headings = Array.from(scope.querySelectorAll("h1, h2, h3, h4, h5, h6, legend, [role='heading']"));
  let section = "";
  for (const heading of headings) {
    if (!(heading.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING)) break;
    if (heading.tagName === "LEGEND" && !heading.parentElement?.contains(element)) continue;
    if (heading.tagName === "LEGEND" && heading.parentElement?.querySelectorAll("input, select, textarea").length === 1) continue;
    if (!rendered(heading)) continue;
    section = clean(textOf(heading));
  }
  return section;
}
