/** DOM helpers: visible text, visibility, label resolution, section context. Page text is data only. */

const SKIP_TEXT = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SELECT", "OPTION", "TEXTAREA", "INPUT", "BUTTON"]);
const REQUIRED_MARK = /\s*(\*|✱|\(required\)|\(bắt buộc\)|\(필수\)|required)\s*$/i;

export function clean(text: string): string {
  let value = text.replace(/\s+/g, " ").trim();
  for (let i = 0; i < 3; i++) value = value.replace(REQUIRED_MARK, "").replace(/^\*\s*/, "").replace(/[:：]\s*$/, "").trim();
  return value.slice(0, 200);
}

/** Text of a node without the text of nested controls (option lists, typed values, buttons). */
export function textOf(node: Node | null): string {
  if (!node) return "";
  if (node.nodeType === Node.TEXT_NODE) return node.textContent || "";
  if (node.nodeType !== Node.ELEMENT_NODE) return "";
  const element = node as Element;
  if (SKIP_TEXT.has(element.tagName) || element.getAttribute("aria-hidden") === "true") return "";
  // Hidden hints inside a label ("No location found") are not part of what the user reads.
  if ((element as HTMLElement).hidden || (element.isConnected && getComputedStyle(element).display === "none")) return "";
  let out = "";
  for (const child of Array.from(element.childNodes)) out += " " + textOf(child);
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

/** Closest short text before the control, within three ancestor levels. */
export function nearbyText(element: Element): string {
  let node: Element | null = element;
  for (let depth = 0; node && depth < 3; depth++, node = node.parentElement) {
    for (let sibling = node.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
      if (sibling.querySelector("input, select, textarea")) break;
      const value = clean(textOf(sibling));
      if (value && value.length <= 120) return value;
      if (value) break;
    }
  }
  return "";
}

/** Label of a radio or checkbox group: legend, labelled group, or the text before its first option. */
export function groupLabel(inputs: HTMLInputElement[]): string {
  const first = inputs[0];
  const fieldset = first.closest("fieldset");
  if (fieldset && inputs.every((input) => fieldset.contains(input))) {
    const legend = fieldset.querySelector("legend");
    if (legend) return clean(textOf(legend));
  }
  const group = first.closest("[role='radiogroup'], [role='group']");
  if (group && inputs.every((input) => group.contains(input))) {
    const value = clean(byIds(group.getAttribute("aria-labelledby")) || group.getAttribute("aria-label") || "");
    if (value) return value;
  }
  let box: Element | null = first.parentElement;
  while (box && !inputs.every((input) => box!.contains(input))) box = box.parentElement;
  if (!box) return "";
  const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
  let text = "";
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (first.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING) break;
    const parent = node.parentElement;
    if (!parent || parent.closest("label")?.querySelector("input") || SKIP_TEXT.has(parent.tagName)) continue;
    text += " " + node.textContent;
  }
  return clean(text) || nearbyText(box);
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
