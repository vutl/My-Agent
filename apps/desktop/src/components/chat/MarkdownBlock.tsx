import { Fragment, MouseEvent, ReactNode, useMemo } from "react";
import katex from "katex";

import type { Citation, RetrievedDocument } from "../../lib/types";

interface MarkdownBlockProps {
  content: string;
  sources?: RetrievedDocument[];
  citations?: Citation[];
  isStreaming?: boolean;
  /** Resolves a relative link (e.g. `evidence.md` in a report); null leaves it as text. */
  resolveLink?: (href: string) => (() => void) | null;
  /** Renders a block image (`![alt](src)`); the default shows https images only. */
  renderImage?: (alt: string, src: string) => ReactNode;
  /** Draws a finished fenced block (```chart, ```mermaid …); null shows it as code. */
  renderCode?: (lang: string, content: string) => ReactNode | null;
}

interface SourceEntry {
  filename?: string | null;
  source_path?: string | null;
  page_number?: number | null;
  chip?: string;
  note?: string;
  url?: string | null;
}
type SourceMap = Map<string, SourceEntry>;

type ReportCellPart =
  | { type: "text"; content: string }
  | { type: "math"; content: string; display: boolean }
  | { type: "link"; content: string; target: string }
  | { type: "anchor"; target: string };
type TableCell = string | ReportCellPart[];

type Block =
  | { type: "anchor"; target: string }
  | { type: "heading"; level: number; content: string }
  | { type: "ul"; items: string[] }
  | { type: "ol"; items: string[] }
  | { type: "table"; headers: TableCell[]; rows: TableCell[][] }
  | { type: "code"; lang: string; content: string; open?: boolean }
  | { type: "math"; content: string }
  | { type: "image"; alt: string; src: string }
  | { type: "paragraph"; content: string };

interface RenderContext {
  sourceMap: SourceMap;
  resolveLink?: (href: string) => (() => void) | null;
  renderImage?: (alt: string, src: string) => ReactNode;
  renderCode?: (lang: string, content: string) => ReactNode | null;
}

const IMAGE_LINE = /^!\[([^\]]*)\]\((<[^>\s]+>|[^)\s]+)\)\s*$/;
// "[W1]: #source-…" reference definitions: they only serve Markdown readers.
const REFERENCE_DEFINITION = /^\[[^\]]+\]:\s+#[\w-]+\s*$/;

export function MarkdownBlock({ content, sources = [], citations = [], isStreaming = false, resolveLink, renderImage, renderCode }: MarkdownBlockProps) {
  const blocks = useMemo(
    () => parseBlocks(content, { isStreaming }),
    [content, isStreaming]
  );
  if (blocks.length === 0) {
    return isStreaming ? <div className="markdown-block streaming" aria-busy="true" /> : null;
  }
  const context: RenderContext = { sourceMap: buildSourceMap(sources, citations), resolveLink, renderImage, renderCode };

  return (
    <div className={`markdown-block${isStreaming ? " streaming" : ""}`} aria-busy={isStreaming}>
      {blocks.map((block, index) => renderBlock(block, index, context))}
    </div>
  );
}

function parseBlocks(content: string, options: { isStreaming?: boolean } = {}): Block[] {
  const lines = content.split("\n");
  const blocks: Block[] = [];
  let index = 0;

  while (index < lines.length) {
    while (index < lines.length && !lines[index].trim()) {
      index += 1;
    }
    if (index >= lines.length) {
      break;
    }

    const line = lines[index];
    const anchor = reportAnchor(line);
    if (anchor) {
      blocks.push({ type: "anchor", target: anchor });
      index += 1;
      continue;
    }
    if (line === "<table>") {
      const table = parseReportTable(lines, index);
      if (table) {
        blocks.push(table.block);
        index = table.nextIndex;
        continue;
      }
    }
    if (line.startsWith("```")) {
      const lang = line.slice(3).trim().toLowerCase();
      index += 1;
      const codeLines: string[] = [];
      while (index < lines.length && !lines[index].startsWith("```")) {
        codeLines.push(lines[index]);
        index += 1;
      }
      const closed = index < lines.length;
      if (closed) {
        index += 1;
      }
      blocks.push({ type: "code", lang, content: codeLines.join("\n").trimEnd(), open: !closed && options.isStreaming });
      continue;
    }

    // Display math: $$ ... $$ or \[ ... \], on one line or spanning lines.
    const mathOpen = line.trim().match(/^(\$\$|\\\[)/);
    if (mathOpen) {
      const close = mathOpen[1] === "$$" ? "$$" : "\\]";
      const first = line.trim().slice(mathOpen[1].length);
      if (first.trimEnd().endsWith(close) && first.trim().length > close.length) {
        blocks.push({ type: "math", content: first.trimEnd().slice(0, -close.length) });
        index += 1;
        continue;
      }
      const mathLines: string[] = first.trim() ? [first] : [];
      let cursor = index + 1;
      let closed = false;
      while (cursor < lines.length) {
        const current = lines[cursor];
        if (current.trimEnd().endsWith(close)) {
          mathLines.push(current.trimEnd().slice(0, -close.length));
          closed = true;
          cursor += 1;
          break;
        }
        mathLines.push(current);
        cursor += 1;
      }
      if (closed || options.isStreaming) {
        if (closed) {
          blocks.push({ type: "math", content: mathLines.join("\n") });
          index = cursor;
          continue;
        }
        break; // unfinished formula while streaming: wait for the closing delimiter
      }
    }

    if (REFERENCE_DEFINITION.test(line.trim())) {
      index += 1;
      continue;
    }
    const image = line.trim().match(IMAGE_LINE);
    if (image) {
      blocks.push({ type: "image", alt: image[1], src: image[2].replace(/^<|>$/g, "") });
      index += 1;
      continue;
    }

    const heading = line.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      blocks.push({ type: "heading", level: heading[1].length, content: heading[2].trim() });
      index += 1;
      continue;
    }

    if (isTableStart(lines, index)) {
      const table = parseTable(lines, index);
      blocks.push(table.block);
      index = table.nextIndex;
      continue;
    }

    if (/^\s*(-|\*)\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\s*(-|\*)\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\s*(-|\*)\s+/, "").trim());
        index += 1;
      }
      blocks.push({ type: "ul", items });
      continue;
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\s*\d+\.\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\s*\d+\.\s+/, "").trim());
        index += 1;
      }
      blocks.push({ type: "ol", items });
      continue;
    }

    const paragraphLines: string[] = [];
    while (index < lines.length) {
      const current = lines[index];
      if (!current.trim()) {
        break;
      }
      // The first line always belongs to this paragraph: a line that only looks like the start of
      // another block (e.g. "$$x$$ [W1]…", an unclosed formula) must not stall the parser.
      if (
        paragraphLines.length > 0 && (
        current.startsWith("```") ||
        /^(\$\$|\\\[)/.test(current.trim()) ||
        /^(#{1,4})\s+/.test(current) ||
        reportAnchor(current) !== null ||
        IMAGE_LINE.test(current.trim()) ||
        REFERENCE_DEFINITION.test(current.trim()) ||
        (current === "<table>" && parseReportTable(lines, index) !== null) ||
        isTableStart(lines, index) ||
        /^\s*(-|\*)\s+/.test(current) ||
        /^\s*\d+\.\s+/.test(current))
      ) {
        break;
      }
      paragraphLines.push(current);
      index += 1;
    }
    if (paragraphLines.length > 0) {
      blocks.push({ type: "paragraph", content: paragraphLines.join("\n") });
    }
  }

  if (options.isStreaming) {
    const tail = flushStreamingTail(lines, index);
    if (tail) {
      blocks.push(tail);
    }
  }

  return blocks;
}

function flushStreamingTail(lines: string[], start: number): Block | null {
  if (start >= lines.length) {
    return null;
  }

  const remaining = lines.slice(start).join("\n").trimEnd();
  if (!remaining) {
    return null;
  }

  if (remaining.startsWith("```")) {
    const firstLine = lines[start];
    const lang = firstLine.slice(3).trim().toLowerCase();
    const codeLines = lines.slice(start + 1);
    return { type: "code", lang, content: codeLines.join("\n"), open: true };
  }

  return { type: "paragraph", content: remaining };
}

function isTableStart(lines: string[], index: number): boolean {
  if (!lines[index]?.includes("|")) {
    return false;
  }
  const separator = lines[index + 1] ?? "";
  return /^\s*\|?[\s|:-]+\|[\s|:-]*$/.test(separator);
}

function parseTable(lines: string[], start: number): { block: Block; nextIndex: number } {
  const headerCells = splitTableRow(lines[start]);
  let index = start + 2;
  const rows: string[][] = [];
  while (index < lines.length && lines[index].includes("|")) {
    rows.push(splitTableRow(lines[index]));
    index += 1;
  }
  return {
    block: { type: "table", headers: headerCells, rows },
    nextIndex: index,
  };
}

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

// Only the research renderer's table grammar is accepted. No HTML is mounted:
// escaped prose becomes React text, formulas go to KaTeX, and the only links
// and anchors use server-generated source/claim destinations.
function reportAnchor(value: string): string | null {
  return value.match(/^<a id="(source-[a-f0-9]{16}|claim-\d+)"><\/a>$/)?.[1] ?? null;
}

function parseReportTable(lines: string[], start: number): { block: Block; nextIndex: number } | null {
  const end = lines.indexOf("</table>", start + 1);
  if (end < 0) return null;
  const source = lines.slice(start + 1, end).join("\n");
  const matches = [...source.matchAll(/<tr>([\s\S]*?)<\/tr>/g)];
  if (!matches.length || matches.map((row) => row[0]).join("\n") !== source) return null;
  const rows: ReportCellPart[][][] = [];
  for (const [index, row] of matches.entries()) {
    const pattern = index === 0 ? /<th>([\s\S]*?)<\/th>/g : /<td(?: id="(claim-\d+)")?>([\s\S]*?)<\/td>/g;
    const cells = [...row[1].matchAll(pattern)];
    if (!cells.length || cells.map((cell) => cell[0]).join("") !== row[1]) return null;
    const parts = cells.map((cell) => {
      const parts = parseReportCell(cell[index === 0 ? 1 : 2], index > 0);
      if (parts && index > 0 && cell[1]) parts.unshift({ type: "anchor", target: cell[1] });
      return parts;
    });
    if (parts.some((cell) => cell === null)) return null;
    rows.push(parts as ReportCellPart[][]);
  }
  const [headers, ...body] = rows;
  if (body.some((row) => row.length !== headers.length)) return null;
  return { block: { type: "table", headers, rows: body }, nextIndex: end + 1 };
}

function parseReportCell(value: string, math = true): ReportCellPart[] | null {
  const parts: ReportCellPart[] = [];
  let index = 0;
  let plain = "";
  const escaped = (at: number) => {
    let previous = at - 1;
    while (previous >= 0 && value[previous] === "\\") previous -= 1;
    return (at - previous - 1) % 2 === 1;
  };
  const flush = () => {
    if (plain) parts.push({ type: "text", content: decodeReportText(plain) });
    plain = "";
  };
  while (index < value.length) {
    if (math && value[index] === "$" && !escaped(index)) {
      const delimiter = value.startsWith("$$", index) ? "$$" : "$";
      let end = index + delimiter.length;
      while (end < value.length && !(value.startsWith(delimiter, end) && !escaped(end))) end += 1;
      if (end < value.length) {
        flush();
        parts.push({ type: "math", content: value.slice(index + delimiter.length, end), display: delimiter === "$$" });
        index = end + delimiter.length;
        continue;
      }
    }
    if (value[index] === "<") {
      flush();
      const link = value.slice(index).match(/^<a href="#(source-[a-f0-9]{16})">\[([WS]\d+)\]<\/a>/);
      const anchor = value.slice(index).match(/^<a id="(claim-\d+)"><\/a>/);
      if (link) {
        parts.push({ type: "link", content: link[2], target: link[1] });
        index += link[0].length;
      } else if (anchor) {
        parts.push({ type: "anchor", target: anchor[1] });
        index += anchor[0].length;
      } else {
        return null;
      }
      continue;
    }
    if (value[index] === ">") return null;
    plain += value[index];
    index += 1;
  }
  flush();
  return parts;
}

function decodeReportText(value: string): string {
  const entities: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#x27;": "'", "&#36;": "$" };
  return value.replace(/&(?:amp|lt|gt|quot|#x27|#36);/g, (entity) => entities[entity]);
}

function renderTableCell(cell: TableCell, context: RenderContext): ReactNode {
  if (typeof cell === "string") return renderInline(cell, context);
  return cell.map((part, index) => {
    switch (part.type) {
      case "text": return <Fragment key={index}>{part.content}</Fragment>;
      case "math": return <span key={index} dangerouslySetInnerHTML={{ __html: renderLatex(part.content, part.display) }} />;
      case "link": return <a key={index} href={`#${part.target}`} onClick={scrollToAnchor}>[{part.content}]</a>;
      case "anchor": return <a key={index} id={part.target} />;
    }
  });
}

function renderBlock(block: Block, index: number, context: RenderContext): ReactNode {
  switch (block.type) {
    case "anchor":
      return <a key={index} id={block.target} />;
    case "heading":
      return renderHeading(block.level, block.content, index, context);
    case "ul":
      return (
        <ul key={index}>
          {block.items.map((item, itemIndex) => (
            <li key={itemIndex}>{renderInline(item, context)}</li>
          ))}
        </ul>
      );
    case "ol":
      return (
        <ol key={index}>
          {block.items.map((item, itemIndex) => (
            <li key={itemIndex}>{renderInline(item, context)}</li>
          ))}
        </ol>
      );
    case "table":
      return (
        <div className="markdown-table-wrap" key={index}>
          <table className="markdown-table">
            <thead>
              <tr>
                {block.headers.map((header, headerIndex) => (
                  <th key={headerIndex}>{renderTableCell(header, context)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {row.map((cell, cellIndex) => (
                    <td key={cellIndex}>{renderTableCell(cell, context)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "code": {
      // Visuals are drawn once their fence is closed; while streaming they show as code.
      const drawn = !block.open && context.renderCode ? context.renderCode(block.lang, block.content) : null;
      if (drawn) return <Fragment key={index}>{drawn}</Fragment>;
      const isDiagram =
        ["text", "ascii", "diagram", "architecture", "pipeline"].includes(block.lang) ||
        /[│▼►┌┐└┘─→]/.test(block.content);
      return (
        <pre key={index} className={isDiagram ? "diagram-block" : undefined}>
          <code>{block.content}</code>
        </pre>
      );
    }
    case "math":
      return (
        <div
          className="math-block"
          key={index}
          dangerouslySetInnerHTML={{ __html: renderLatex(block.content, true) }}
        />
      );
    case "image":
      return (
        <Fragment key={index}>
          {context.renderImage ? context.renderImage(block.alt, block.src)
            : /^https:\/\//i.test(block.src) ? <img className="markdown-inline-image" alt={block.alt} src={block.src} />
            : <p>{block.alt}</p>}
        </Fragment>
      );
    case "paragraph":
      return (
        <p key={index}>
          {block.content.split("\n").map((line, lineIndex) => (
            <Fragment key={lineIndex}>
              {lineIndex > 0 ? <br /> : null}
              {renderInline(line, context)}
            </Fragment>
          ))}
        </p>
      );
    default:
      return null;
  }
}

function renderHeading(
  level: number,
  text: string,
  key: string | number,
  context: RenderContext
): ReactNode {
  const content = renderInline(text, context);
  if (level === 1) return <h1 key={key}>{content}</h1>;
  if (level === 2) return <h2 key={key}>{content}</h2>;
  if (level === 3) return <h3 key={key}>{content}</h3>;
  return <h4 key={key}>{content}</h4>;
}

const INLINE_TOKENS = new RegExp(
  [
    String.raw`\\\(.+?\\\)`,                                   // \( … \)
    String.raw`\$\$[^$\n]+\$\$`, String.raw`\$[^$\n]+\$`,          // $$ … $$, $ … $
    String.raw`!?\[[^\]\n]+\]\((?:<[^>\s]+>|[^)\s]+)\)`,          // [text](url), ![alt](src)
    String.raw`<https?:\/\/[^>\s]+>`,                             // <https://…>
    String.raw`\\\[[^\]\n]*?\\\]`,                                // \[W1\] (escaped brackets)
    String.raw`\*\*[^*]+\*\*`, String.raw`\*[^*\n]+\*`, "`[^`]+`", String.raw`\[[^\]]+\]`,
  ].map((pattern) => `(?:${pattern})`).join("|"),
  "g",
);
const INLINE_LINK = /^(!?)\[([^\]\n]+)\]\((?:<([^>\s]+)>|([^)\s]+))\)$/;

function renderInline(text: string, context: RenderContext): ReactNode[] {
  const { sourceMap } = context;
  const parts = splitTokens(text, INLINE_TOKENS);
  return parts.map((part, index) => {
    const link = part.match(INLINE_LINK);
    if (link) {
      return renderLink(link[2], link[3] ?? link[4], index, context, link[1] === "!");
    }
    if (/^<https?:\/\/[^>\s]+>$/.test(part)) {
      const url = part.slice(1, -1);
      return renderLink(url, url, index, context);
    }
    if (/^\\\[[^\]\n]*?\\\]$/.test(part)) {
      return <Fragment key={index}>[{part.slice(2, -2)}]</Fragment>;
    }
    if (part.startsWith("\\(") && part.endsWith("\\)")) {
      return (
        <span key={index} dangerouslySetInnerHTML={{ __html: renderLatex(part.slice(2, -2), false) }} />
      );
    }
    if (part.startsWith("$$") && part.endsWith("$$") && part.length > 4) {
      return <span key={index} dangerouslySetInnerHTML={{ __html: renderLatex(part.slice(2, -2), false) }} />;
    }
    if (part.startsWith("$") && part.endsWith("$") && part.length > 2) {
      const body = part.slice(1, -1);
      // "$5 and $10" is money, not math: require a LaTeX-looking body.
      if (looksLikeLatex(body)) {
        return <span key={index} dangerouslySetInnerHTML={{ __html: renderLatex(body, false) }} />;
      }
      return <Fragment key={index}>{renderPlainText(part, index)}</Fragment>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("[") && part.endsWith("]")) {
      const label = part.slice(1, -1);
      const source = sourceMap.get(label);
      if (source) {
        return (
          <button
            className="source-chip"
            key={index}
            onClick={() => copySource(source)}
            title={sourceTitle(source)}
            type="button"
          >
            {source.chip ?? label}
          </button>
        );
      }
    }
    if (/^\[SOURCE \d+\]$/.test(part)) {
      return (
        <span className="source-chip" key={index}>
          {part}
        </span>
      );
    }
    return renderPlainText(part, index);
  });
}

function splitTokens(text: string, pattern: RegExp): string[] {
  const parts: string[] = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const at = match.index ?? 0;
    if (at > last) parts.push(text.slice(last, at));
    parts.push(match[0]);
    last = at + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function renderLink(label: string, href: string, key: number, context: RenderContext, image = false): ReactNode {
  if (image) {
    return /^https:\/\//i.test(href)
      ? <img key={key} className="markdown-inline-image" alt={label} src={href} />
      : <Fragment key={key}>{label}</Fragment>;
  }
  // Report citations ([W4](#source-…), [W4 tr. 3](<…#page=3>)) read as bracketed labels, not bare words.
  const citation = /^[WS]\d+(?: (?:tr\.|p\.) \d+)?$/.test(label);
  if (/^#[A-Za-z][\w-]*$/.test(href)) {
    return (
      <a key={key} href={href} onClick={scrollToAnchor} className={citation ? "markdown-cite" : undefined}>
        {citation ? `[${label}]` : label}
      </a>
    );
  }
  if (/^https?:\/\//i.test(href)) {
    return (
      <a key={key} href={href} target="_blank" rel="noopener noreferrer" title={href}
        className={citation ? "markdown-cite" : undefined}>
        {citation ? `[${label}]` : label}
      </a>
    );
  }
  const open = context.resolveLink?.(href);
  if (open) {
    return (
      <a key={key} href={href} onClick={(event) => { event.preventDefault(); open(); }}>
        {label}
      </a>
    );
  }
  return <Fragment key={key}>{label}</Fragment>;
}

/** In-document links (#source-…, #claim-…) scroll inside the rendered block that holds them. */
function scrollToAnchor(event: MouseEvent<HTMLAnchorElement>) {
  const id = event.currentTarget.getAttribute("href")?.slice(1);
  if (!id) return;
  event.preventDefault();
  const scope = event.currentTarget.closest("[data-anchor-scope]") ?? event.currentTarget.closest(".markdown-block");
  const target = scope?.querySelector<HTMLElement>(`#${CSS.escape(id)}`) ?? document.getElementById(id);
  if (!target) return;
  // An empty <a id> has no box: scroll to what follows it.
  const box = (target.textContent ? target : target.parentElement?.tagName === "TD" ? target.parentElement : target.nextElementSibling) as HTMLElement | null;
  (box ?? target).scrollIntoView({ behavior: "smooth", block: "start" });
  const flash = (box ?? target);
  flash.classList.add("markdown-flash");
  window.setTimeout(() => flash.classList.remove("markdown-flash"), 1600);
}

function renderPlainText(text: string, key: string | number): ReactNode {
  const cleaned = cleanupOrphanMarkdown(text).replace(/\\([\\`*_{}\[\]()#+\-.!|>])/g, "$1");
  const label = cleaned.match(/^([^:\n]{2,64}:)(\s+.+)$/);
  if (label && !/[.!?]$/.test(label[1])) {
    return (
      <Fragment key={key}>
        <strong>{label[1]}</strong>
        {label[2]}
      </Fragment>
    );
  }
  return <Fragment key={key}>{cleaned}</Fragment>;
}

function cleanupOrphanMarkdown(text: string): string {
  return text
    .replace(/:\*(?=\s|$)/g, ":")
    .replace(/([\p{L}\p{N})\]])\*(?=([.,;:!?)]|\s|$))/gu, "$1")
    .replace(/^\*\s+(?=\S)/, "");
}

function looksLikeLatex(body: string): boolean {
  const trimmed = body.trim();
  if (!trimmed || /^\s|\s$/.test(body)) return false;
  return /[\\^_{}=]/.test(trimmed) || /^[A-Za-z]$/.test(trimmed);
}

function renderLatex(source: string, displayMode: boolean): string {
  try {
    return katex.renderToString(source, { displayMode, throwOnError: false, strict: "ignore" });
  } catch {
    return escapeHtml(renderMathInline(source));
  }
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] ?? char);
}

function renderMathInline(raw: string): string {
  const normalized = raw.trim();
  const replacements: Record<string, string> = {
    "\\rightarrow": "→",
    "rightarrow": "→",
    "\\to": "→",
    "to": "→",
    "\\leftarrow": "←",
    "leftarrow": "←",
    "\\leftrightarrow": "↔",
    "leftrightarrow": "↔",
    "\\Rightarrow": "⇒",
    "Rightarrow": "⇒",
    "\\times": "×",
    "times": "×",
    "\\cdot": "·",
    "cdot": "·",
    "\\alpha": "α",
    "alpha": "α",
    "\\beta": "β",
    "beta": "β",
    "\\gamma": "γ",
    "gamma": "γ",
    "\\sigma": "σ",
    "sigma": "σ",
  };
  return replacements[normalized] ?? normalized.replace(/\\/g, "");
}

function buildSourceMap(sources: RetrievedDocument[], citations: Citation[]): SourceMap {
  const sourceMap: SourceMap = new Map();
  sources.forEach((source, index) => {
    if (source.citation_label) {
      sourceMap.set(source.citation_label, source);
    }
    sourceMap.set(`SOURCE ${index + 1}`, source);
  });
  for (const citation of citations) {
    if (!citation.id) continue;
    const page = typeof citation.page_number === "number" ? ` p.${citation.page_number}` : "";
    const whole = citation.whole_document ? " (whole document)" : "";
    sourceMap.set(citation.id, {
      filename: citation.filename,
      source_path: citation.source_path,
      page_number: citation.page_number,
      chip: citation.id,
      url: citation.url,
      note: citation.url
        ? `${citation.title || citation.url}\n${citation.url}`
        : `${citation.filename || citation.title || citation.id}${page}${whole}`,
    });
  }
  return sourceMap;
}

function sourceTitle(source: SourceEntry): string {
  if (source.note) return source.note;
  const page = typeof source.page_number === "number" ? ` page ${source.page_number}` : "";
  return `${source.filename}${page}\n${source.source_path}\nClick to copy source path`;
}

function copySource(source: SourceEntry) {
  if (source.url) {
    // Web sources open in the browser; the link is copied as well in case the
    // desktop shell blocks new windows.
    void navigator.clipboard?.writeText(source.url);
    window.open(source.url, "_blank", "noopener,noreferrer");
    return;
  }
  if (!source.source_path) return;
  const page = typeof source.page_number === "number" ? `#page=${source.page_number}` : "";
  void navigator.clipboard?.writeText(`${source.source_path}${page}`);
}
