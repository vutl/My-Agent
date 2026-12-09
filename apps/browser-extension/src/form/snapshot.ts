/** Clone only: capturing an open menu must not focus, blur or otherwise interact with the page. */
export const HTML_LIMIT = 4_800_000;
export const BODY_LIMIT = 5_000_000;
export interface Snapshot { url: string; title: string; html: string; }

export function capturePage(): Snapshot {
  if (!/^https?:$/.test(location.protocol)) throw new Error("Open an HTTP(S) page to capture.");
  const clone = document.documentElement.cloneNode(true) as HTMLElement;
  clone.querySelectorAll("script, noscript, iframe").forEach((node) => node.remove());
  for (const style of clone.querySelectorAll("style")) {
    if (new TextEncoder().encode(style.textContent || "").length > 200_000) style.textContent = "";
  }
  for (const input of clone.querySelectorAll<HTMLInputElement>("input")) {
    if (["password", "hidden", "file"].includes(input.type)) {
      input.removeAttribute("value");
      input.value = "";
    }
  }
  const html = "<!doctype html>\n" + clone.outerHTML;
  if (new TextEncoder().encode(html).length > HTML_LIMIT) throw new Error("Page exceeds capture budget.");
  return { url: location.href, title: document.title.slice(0, 500), html };
}
