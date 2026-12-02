import { useEffect, useId, useState } from "react";
import DOMPurify from "dompurify";

let ready: Promise<typeof import("mermaid").default> | null = null;

function loadMermaid() {
  // Loaded on first use: most answers never draw a diagram.
  ready ??= import("mermaid").then(({ default: mermaid }) => {
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      htmlLabels: false,
      flowchart: { htmlLabels: false, curve: "basis", padding: 12 },
      theme: "base",
      themeVariables: {
        fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
        fontSize: "14px",
        primaryColor: "#eef3fb",
        primaryBorderColor: "#7d9cc7",
        primaryTextColor: "#1c1c1a",
        secondaryColor: "#f3eefc",
        tertiaryColor: "#fafaf9",
        lineColor: "#8a8a86",
        textColor: "#1c1c1a",
        clusterBkg: "#fafaf9",
        clusterBorder: "#d6d6d3",
        edgeLabelBackground: "#ffffff",
      },
    });
    return mermaid;
  });
  return ready;
}

// Links inside a drawing may only point inside it (#icon-…, #arrow), never at a file or URL.
DOMPurify.addHook("uponSanitizeAttribute", (_node, data) => {
  if ((data.attrName === "href" || data.attrName === "xlink:href") && !/^#[A-Za-z][\w-]*$/.test(data.attrValue.trim())) {
    data.keepAttr = false;
  }
});

export function sanitizeSvg(svg: string): string {
  return DOMPurify.sanitize(svg, {
    USE_PROFILES: { svg: true, svgFilters: true },
    ADD_TAGS: ["use", "symbol"],
    ADD_ATTR: ["href", "xlink:href"],
  });
}

/** Mermaid scales the diagram down to the column; keep its own size (the block scrolls instead). */
function naturalSize(svg: string): string {
  const width = svg.match(/viewBox="[-\d.]+ [-\d.]+ ([\d.]+) [\d.]+"/)?.[1];
  if (!width) return svg;
  return svg.replace(/<svg([^>]*)>/, (_tag, attributes: string) =>
    `<svg${attributes.replace(/\swidth="[^"]*"/, "").replace(/\sstyle="[^"]*"/, "")} width="${Math.ceil(Number(width))}" style="max-width:none">`);
}

export function MermaidBlock({ source }: { source: string }) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const [svg, setSvg] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setError("");
    loadMermaid()
      .then((mermaid) => mermaid.render(`mermaid-${id}-${Date.now()}`, source))
      .then(({ svg: rendered }) => live && setSvg(naturalSize(sanitizeSvg(rendered))))
      .catch((failure) => live && setError(failure instanceof Error ? failure.message.split("\n")[0] : "lỗi cú pháp"));
    return () => {
      live = false;
    };
  }, [id, source]);

  if (error) {
    return (
      <div className="visual-error">
        <span>Không vẽ được sơ đồ: {error}</span>
        <pre><code>{source}</code></pre>
      </div>
    );
  }
  if (!svg) return <div className="visual-block visual-block--loading">Đang vẽ sơ đồ…</div>;
  return <div className="visual-block visual-block--mermaid" dangerouslySetInnerHTML={{ __html: svg }} />;
}
