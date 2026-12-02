import { useEffect, useMemo, useRef, useState } from "react";

import {
  getReportText,
  getResearchReport,
  listResearchReports,
  reportFileUrl,
  type ResearchListItem,
  type ResearchReport,
} from "../../lib/api";
import { renderVisualCode } from "../chat/visuals/VisualBlock";
import { MarkdownBlock } from "../chat/MarkdownBlock";
import { renderMarkdownImage } from "../chat/MarkdownImage";

export const OPEN_REPORT_EVENT = "aya:open-report";

/** Ask the chat page to show a research report (or the list, with no id) in the side panel. */
export function openReport(taskId: string | null) {
  window.dispatchEvent(new CustomEvent(OPEN_REPORT_EVENT, { detail: { taskId } }));
}

type Tab = "report" | "evidence" | "sources";

interface ReportPanelProps {
  taskId: string | null;
  onSelect: (taskId: string | null) => void;
  onClose: () => void;
}

export function ReportPanel({ taskId, onSelect, onClose }: ReportPanelProps) {
  return (
    <aside className="report-panel" aria-label="Báo cáo nghiên cứu">
      {taskId ? (
        <ReportView key={taskId} taskId={taskId} onBack={() => onSelect(null)} onClose={onClose} />
      ) : (
        <ReportList onSelect={onSelect} onClose={onClose} />
      )}
    </aside>
  );
}

function ReportList({ onSelect, onClose }: { onSelect: (taskId: string) => void; onClose: () => void }) {
  const [items, setItems] = useState<ResearchListItem[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    listResearchReports()
      .then((list) => live && setItems(list))
      .catch((failure) => live && setError(failure instanceof Error ? failure.message : "Không tải được"));
    return () => {
      live = false;
    };
  }, []);

  return (
    <>
      <header className="report-panel__head">
        <div className="report-panel__title-row">
          <strong className="report-panel__title">Báo cáo nghiên cứu</strong>
          <CloseButton onClose={onClose} />
        </div>
      </header>
      <div className="report-panel__body">
        {error ? <p className="report-panel__error">⚠ {error}</p> : null}
        {items === null && !error ? <p className="report-panel__muted">Đang tải…</p> : null}
        {items?.length === 0 ? <p className="report-panel__muted">Chưa có báo cáo nào.</p> : null}
        <ul className="report-list">
          {items?.map((item) => (
            <li key={item.task_id}>
              <button type="button" disabled={!item.has_report} onClick={() => onSelect(item.task_id)}>
                <span className="report-list__question">{item.question}</span>
                <span className="report-list__meta">
                  {formatDate(item.created_at)} · {depthLabel(item.depth)} ·{" "}
                  {item.has_report ? statusLabel(item.report_status) : taskStatusLabel(item.status)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}

function ReportView({ taskId, onBack, onClose }: { taskId: string; onBack: () => void; onClose: () => void }) {
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("report");
  const [evidence, setEvidence] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const bodyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    getResearchReport(taskId)
      .then((loaded) => live && setReport(loaded))
      .catch((failure) => live && setError(failure instanceof Error ? failure.message : "Không tải được báo cáo"));
    return () => {
      live = false;
    };
  }, [taskId]);

  useEffect(() => {
    if (tab !== "evidence" || evidence !== null || !report?.files.evidence) return;
    let live = true;
    getReportText(taskId, "evidence")
      .then((text) => live && setEvidence(text))
      .catch(() => live && setEvidence("_Không tải được phụ lục bằng chứng._"));
    return () => {
      live = false;
    };
  }, [tab, evidence, report, taskId]);

  useEffect(() => {
    bodyRef.current?.scrollTo({ top: 0 });
  }, [tab]);

  const outline = useMemo(() => (report ? headings(report.text) : []), [report]);

  if (error) {
    return (
      <>
        <PanelHead onBack={onBack} onClose={onClose} title="Báo cáo" />
        <div className="report-panel__body">
          <p className="report-panel__error">⚠ {error}</p>
        </div>
      </>
    );
  }
  if (!report) {
    return (
      <>
        <PanelHead onBack={onBack} onClose={onClose} title="Báo cáo" />
        <div className="report-panel__body">
          <p className="report-panel__muted">Đang tải báo cáo…</p>
        </div>
      </>
    );
  }

  const jump = (index: number) => {
    const target = bodyRef.current?.querySelectorAll(".markdown-block > h2")[index];
    target?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const copyFolder = () => {
    if (!report.folder) return;
    void navigator.clipboard?.writeText(report.folder).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };

  return (
    <>
      <PanelHead onBack={onBack} onClose={onClose} title={report.question}>
        <div className="report-panel__meta">
          <span className={`report-chip report-chip--${report.report_status ?? "unknown"}`}>
            {statusLabel(report.report_status)}
          </span>
          <span>{depthLabel(report.depth)}</span>
          <span>{formatDate(report.created_at)}</span>
          <span>{report.sources.length} nguồn</span>
        </div>
        <div className="report-panel__actions">
          {report.files.pdf ? (
            <a className="report-action report-action--primary" href={reportFileUrl(taskId, "pdf")} target="_blank" rel="noreferrer">
              Mở PDF
            </a>
          ) : (
            <span className="report-action report-action--disabled" title={report.pdf_reason ?? undefined}>
              Chưa có PDF
            </span>
          )}
          {report.files.pdf ? (
            <a className="report-action" href={reportFileUrl(taskId, "pdf", true)} download="report.pdf">
              Tải PDF
            </a>
          ) : null}
          {report.files.markdown ? (
            <a className="report-action" href={reportFileUrl(taskId, "markdown", true)} download="report.md">
              Tải .md
            </a>
          ) : null}
          {report.files.typst ? (
            <a className="report-action" href={reportFileUrl(taskId, "typst", true)} download="report.typ">
              Tải .typ
            </a>
          ) : null}
          {report.folder ? (
            <button type="button" className="report-action" onClick={copyFolder} title={report.folder}>
              {copied ? "Đã chép" : "Chép đường dẫn"}
            </button>
          ) : null}
        </div>
        <nav className="report-tabs" role="tablist">
          <TabButton tab="report" current={tab} onSelect={setTab}>Báo cáo</TabButton>
          {report.files.evidence ? (
            <TabButton tab="evidence" current={tab} onSelect={setTab}>Bằng chứng</TabButton>
          ) : null}
          <TabButton tab="sources" current={tab} onSelect={setTab}>Nguồn ({report.sources.length})</TabButton>
        </nav>
      </PanelHead>
      <div className="report-panel__body" ref={bodyRef} data-anchor-scope>
        {tab === "report" ? (
          <>
            {outline.length > 2 ? (
              <details className="report-outline">
                <summary>Mục lục</summary>
                <ol>
                  {outline.map((title, index) => (
                    <li key={index}>
                      <button type="button" onClick={() => jump(index)}>{title}</button>
                    </li>
                  ))}
                </ol>
              </details>
            ) : null}
            <MarkdownBlock
              content={report.text.replace(/^(Trạng thái kiểm chứng|Verification status):.*$/m, "")}
              renderImage={renderMarkdownImage}
              renderCode={renderVisualCode}
              resolveLink={(href) => (href === "evidence.md" && report.files.evidence ? () => setTab("evidence") : null)}
            />
          </>
        ) : null}
        {tab === "evidence" ? (
          evidence === null ? <p className="report-panel__muted">Đang tải…</p> : <MarkdownBlock content={evidence} renderImage={renderMarkdownImage} />
        ) : null}
        {tab === "sources" ? (
          <ol className="report-sources">
            {report.sources.map((source) => (
              <li key={source.id}>
                <span className="report-sources__label">{source.id}</span>
                {source.url ? (
                  <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title || source.url}</a>
                ) : (
                  <span>{source.title}</span>
                )}
                {source.url ? <small>{hostname(source.url)}</small> : null}
              </li>
            ))}
          </ol>
        ) : null}
      </div>
    </>
  );
}

function PanelHead({ title, onBack, onClose, children }: {
  title: string;
  onBack: () => void;
  onClose: () => void;
  children?: React.ReactNode;
}) {
  return (
    <header className="report-panel__head">
      <div className="report-panel__title-row">
        <button type="button" className="report-panel__back" onClick={onBack} title="Tất cả báo cáo">
          ‹ Báo cáo
        </button>
        <CloseButton onClose={onClose} />
      </div>
      <h2 className="report-panel__title" title={title}>{title}</h2>
      {children}
    </header>
  );
}

function CloseButton({ onClose }: { onClose: () => void }) {
  return (
    <button type="button" className="report-panel__close" onClick={onClose} aria-label="Đóng panel báo cáo" title="Đóng">
      ×
    </button>
  );
}

function TabButton({ tab, current, onSelect, children }: {
  tab: Tab;
  current: Tab;
  onSelect: (tab: Tab) => void;
  children: React.ReactNode;
}) {
  return (
    <button type="button" role="tab" aria-selected={tab === current}
      className={tab === current ? "report-tab report-tab--active" : "report-tab"} onClick={() => onSelect(tab)}>
      {children}
    </button>
  );
}

/** Section titles (## …) in report order, matching the rendered <h2> elements. */
export function headings(text: string): string[] {
  const titles: string[] = [];
  let fenced = false;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) fenced = !fenced;
    const match = !fenced && line.match(/^##\s+(.+)$/);
    if (match) titles.push(match[1].trim());
  }
  return titles;
}

export function statusLabel(status: string | null | undefined): string {
  if (status === "verified") return "Đã kiểm chứng";
  if (status === "partial") return "Kiểm chứng một phần";
  return status ? status : "Chưa rõ";
}

function taskStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    running: "đang chạy", planning: "đang lập kế hoạch", waiting_user: "chờ duyệt", paused: "tạm dừng",
    failed: "thất bại", cancelled: "đã huỷ", done: "xong",
  };
  return labels[status] ?? status;
}

function depthLabel(depth: string): string {
  return ({ quick: "Nhanh", standard: "Tiêu chuẩn", deep: "Sâu" } as Record<string, string>)[depth] ?? depth;
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}
