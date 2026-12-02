import { useMemo } from "react";

import { sanitizeSvg } from "./MermaidBlock";

/** A diagram the model drew as SVG: scripts, handlers and external references are stripped. */
export function SvgBlock({ source }: { source: string }) {
  const svg = useMemo(() => {
    const clean = sanitizeSvg(source.trim());
    if (!/^<svg[\s>]/i.test(clean.trim())) return "";
    // Scale with the column: drop fixed sizes, keep (or derive) the viewBox.
    return clean.replace(/<svg([^>]*)>/i, (_tag, attributes: string) => {
      const width = attributes.match(/\swidth="([\d.]+)(?:px)?"/)?.[1];
      const height = attributes.match(/\sheight="([\d.]+)(?:px)?"/)?.[1];
      let rest = attributes.replace(/\s(width|height)="[^"]*"/g, "");
      if (!/viewBox=/i.test(rest) && width && height) rest += ` viewBox="0 0 ${width} ${height}"`;
      return `<svg${rest} preserveAspectRatio="xMidYMid meet">`;
    });
  }, [source]);
  if (!svg) {
    return (
      <div className="visual-error">
        <span>Không hiển thị được hình SVG.</span>
      </div>
    );
  }
  return <div className="visual-block visual-block--svg" dangerouslySetInnerHTML={{ __html: svg }} />;
}
