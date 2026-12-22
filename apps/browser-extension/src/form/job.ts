/** Job identity checks shared by the content script and the side panel (no DOM access). */
import type { JobContext, PageContext } from "./questions";

const IDENTITY: (keyof JobContext)[] = ["posting_id", "title", "company", "country", "city", "location", "description"];
/** Character counters ("0/3000") change as soon as a field is typed in; they never identify a job. */
const COUNTERS = /\b\d+\s*\/\s*\d+\b/g;
const squeeze = (text: string) => text.replace(COUNTERS, "#").replace(/\s+/g, " ").trim();

/**
 * Whether two page contexts describe the same application. The visible page text (`job.text`) holds
 * field-local text such as live counters and validation messages, so it is compared only when it is the
 * job's identity (the backend's fallback: no posting id and no title + company), with counters masked.
 */
export function sameJob(a: PageContext, b: PageContext): boolean {
  if (a.url !== b.url) return false;
  const ja = a.job || {}, jb = b.job || {};
  if (IDENTITY.some((key) => (ja[key] || "") !== (jb[key] || ""))) return false;
  const identified = !!ja.posting_id || (!!ja.title && !!ja.company);
  return identified || squeeze(ja.text || "") === squeeze(jb.text || "");
}
