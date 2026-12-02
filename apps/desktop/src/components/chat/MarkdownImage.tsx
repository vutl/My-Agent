import { useState } from "react";

import { API_BASE_URL } from "../../lib/api";
import { FigureLightbox, type FigurePreview } from "./FigureLightbox";

/** Images come only from the backend (report figures, library pages) or https. */
export function markdownImageUrl(src: string): string | null {
  if (/^https:\/\//i.test(src)) return src;
  if (/^\/(research|rag|files|documents)\//.test(src)) return `${API_BASE_URL}${src}`;
  return null;
}

/** A figure in Markdown content: framed, zooms into the lightbox on click. */
export function MarkdownImage({ alt, src }: { alt: string; src: string }) {
  const [preview, setPreview] = useState<FigurePreview | null>(null);
  const url = markdownImageUrl(src);
  if (!url) return <p>{alt}</p>;
  return (
    <figure className="markdown-figure">
      <button type="button" className="markdown-figure__open" aria-label={`Xem lớn: ${alt}`}
        onClick={() => setPreview({ imageUrl: url, caption: alt })}>
        <img alt={alt} src={url} loading="lazy" />
      </button>
      <FigureLightbox figure={preview} onClose={() => setPreview(null)} />
    </figure>
  );
}

export const renderMarkdownImage = (alt: string, src: string) => <MarkdownImage alt={alt} src={src} />;
