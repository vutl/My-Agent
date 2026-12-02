import { reportFileUrl } from "../../lib/api";
import { headings, openReport } from "./ReportPanel";

export const REPORT_MESSAGE_PREFIX = "task-report:";

/** The chat shows a finished research report as a card; the report opens in the side panel. */
export function ReportCard({ taskId, content }: { taskId: string; content: string }) {
  const title = content.match(/^#\s+(.+)$/m)?.[1]?.trim() || "Báo cáo nghiên cứu";
  const sections = headings(content).length;
  const sources = new Set(content.match(/\[[WS]\d+\]/g) ?? []).size;
  const figures = (content.match(/^!\[/gm) ?? []).length;
  const partial = /^Trạng thái kiểm chứng:\s*partial/m.test(content);
  return (
    <section className="report-card">
      <div className="report-card__icon" aria-hidden="true">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
          <path d="M4 2.5h6.5L14 6v9.5H4z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
          <path d="M10.5 2.5V6H14M6.5 9h5M6.5 11.5h5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
        </svg>
      </div>
      <div className="report-card__main">
        <span className="report-card__kicker">Báo cáo nghiên cứu{partial ? " · kiểm chứng một phần" : ""}</span>
        <strong className="report-card__title" title={title}>{title}</strong>
        <span className="report-card__meta">
          {sections} mục · {sources} nguồn{figures ? ` · ${figures} hình` : ""}
        </span>
      </div>
      <div className="report-card__actions">
        <button type="button" className="report-action report-action--primary" onClick={() => openReport(taskId)}>
          Mở báo cáo
        </button>
        <a className="report-action" href={reportFileUrl(taskId, "pdf")} target="_blank" rel="noreferrer">
          PDF
        </a>
      </div>
    </section>
  );
}
