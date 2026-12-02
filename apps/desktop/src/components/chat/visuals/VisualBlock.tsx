import type { ReactNode } from "react";

import { ChartBlock } from "./ChartBlock";
import { MermaidBlock } from "./MermaidBlock";
import { SvgBlock } from "./SvgBlock";

/** Fenced blocks the app draws instead of showing as code: ```chart, ```mermaid, ```svg. */
export function renderVisualCode(lang: string, content: string): ReactNode | null {
  if (lang === "chart") return <ChartBlock source={content} />;
  if (lang === "mermaid") return <MermaidBlock source={content} />;
  if (lang === "svg") return <SvgBlock source={content} />;
  return null;
}
