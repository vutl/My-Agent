import { useMemo, useState } from "react";

/**
 * ```chart blocks: a small JSON spec the model writes, drawn here as SVG.
 *
 *   { "type": "bar" | "line" | "scatter",
 *     "title": "…", "note": "…",
 *     "x": { "label": "…", "categories": ["PPO", "QR-DQN"] },      // bar/line by category
 *     "y": { "label": "…", "unit": "%", "min": 0, "max": 40 },
 *     "series": [{ "name": "VisDrone", "data": [7.4, 19] }],       // numbers by category,
 *                                                                   // or [{ "x": 1, "y": 2, "label": "A" }]
 *     "reference": { "x": 0, "y": 0 } }                             // dashed zero/threshold lines
 */

// Validated categorical order (light surface); scatter is capped at the first three.
const SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const W = 640;
const H = 340;
const PAD = { top: 16, right: 20, bottom: 52, left: 58 };

export interface ChartPoint {
  x: number | string;
  y: number;
  label?: string;
}

export interface ChartSeries {
  name: string;
  points: ChartPoint[];
}

export interface ChartSpec {
  type: "bar" | "line" | "scatter";
  title?: string;
  note?: string;
  xLabel?: string;
  yLabel?: string;
  unit?: string;
  categories: string[] | null;
  yMin?: number;
  yMax?: number;
  reference?: { x?: number; y?: number };
  series: ChartSeries[];
}

/** Parse and check a chart spec; a reason string when it cannot be drawn. */
export function parseChartSpec(raw: string): ChartSpec | string {
  let data: Record<string, unknown>;
  try {
    data = JSON.parse(raw);
  } catch {
    return "JSON không hợp lệ";
  }
  if (!data || typeof data !== "object") return "spec không hợp lệ";
  const type = String(data.type ?? "bar");
  if (!["bar", "line", "scatter"].includes(type)) return `loại biểu đồ chưa hỗ trợ: ${type}`;
  const x = (data.x ?? {}) as Record<string, unknown>;
  const y = (data.y ?? {}) as Record<string, unknown>;
  const categories = Array.isArray(x.categories) ? x.categories.map(String) : null;
  const rawSeries = Array.isArray(data.series) ? data.series : [];
  const series: ChartSeries[] = [];
  for (const [index, item] of rawSeries.entries()) {
    const entry = (item ?? {}) as Record<string, unknown>;
    const values = Array.isArray(entry.data) ? entry.data : [];
    const points: ChartPoint[] = [];
    for (const [position, value] of values.entries()) {
      if (typeof value === "number" && Number.isFinite(value)) {
        if (!categories || position >= categories.length) return "số giá trị vượt số nhóm trên trục x";
        points.push({ x: categories[position], y: value });
      } else if (value && typeof value === "object") {
        const point = value as Record<string, unknown>;
        const py = Number(point.y);
        const px = typeof point.x === "string" ? point.x : Number(point.x);
        if (!Number.isFinite(py) || (typeof px === "number" && !Number.isFinite(px))) return "điểm dữ liệu thiếu x/y";
        points.push({ x: px, y: py, label: point.label ? String(point.label) : undefined });
      } else if (value !== null) {
        return "giá trị dữ liệu không phải số";
      }
    }
    series.push({ name: String(entry.name ?? `Chuỗi ${index + 1}`), points });
  }
  if (!series.length || series.every((s) => !s.points.length)) return "không có dữ liệu";
  if (series.length > SERIES.length) return "quá nhiều chuỗi dữ liệu (tối đa 8)";
  if ((type === "bar" || type === "line") && !categories && series.some((s) => s.points.some((p) => typeof p.x === "string")))
    return "thiếu x.categories";
  const reference = (data.reference ?? undefined) as ChartSpec["reference"];
  return {
    type: type as ChartSpec["type"],
    title: data.title ? String(data.title) : undefined,
    note: data.note ? String(data.note) : undefined,
    xLabel: x.label ? String(x.label) : undefined,
    yLabel: y.label ? String(y.label) : undefined,
    unit: y.unit ? String(y.unit) : undefined,
    categories,
    yMin: typeof y.min === "number" ? y.min : undefined,
    yMax: typeof y.max === "number" ? y.max : undefined,
    reference: reference && typeof reference === "object" ? reference : undefined,
    series,
  };
}

/** Round axis ticks covering [low, high]. */
export function niceTicks(low: number, high: number, count = 5): number[] {
  if (low === high) {
    low -= 1;
    high += 1;
  }
  const raw = (high - low) / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((m) => m >= raw) ?? raw;
  const ticks: number[] = [];
  for (let value = Math.floor(low / step) * step; value <= high + step * 1e-9; value += step) {
    ticks.push(Number(value.toFixed(10)));
  }
  if (ticks[ticks.length - 1] < high) ticks.push(ticks[ticks.length - 1] + step);
  return ticks;
}

function format(value: number, unit?: string): string {
  const text = Math.abs(value) >= 1000 ? value.toLocaleString() : String(Number(value.toFixed(3)));
  return unit ? `${text}${unit === "%" ? "" : " "}${unit}` : text;
}

interface Hover {
  x: number;
  y: number;
  title: string;
  rows: { name: string; value: string; color: string }[];
}

export function ChartBlock({ source }: { source: string }) {
  const spec = useMemo(() => parseChartSpec(source), [source]);
  const [hover, setHover] = useState<Hover | null>(null);
  const [table, setTable] = useState(false);

  if (typeof spec === "string") {
    return (
      <div className="visual-error">
        <span>Không vẽ được biểu đồ: {spec}</span>
        <pre><code>{source}</code></pre>
      </div>
    );
  }

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const values = spec.series.flatMap((s) => s.points.map((p) => p.y));
  if (spec.reference?.y !== undefined) values.push(spec.reference.y);
  const minValue = Math.min(...values, spec.type === "bar" ? 0 : Infinity);
  const maxValue = Math.max(...values, spec.type === "bar" ? 0 : -Infinity);
  const yTicks = niceTicks(spec.yMin ?? minValue, spec.yMax ?? maxValue);
  const yLow = spec.yMin ?? yTicks[0];
  const yHigh = spec.yMax ?? yTicks[yTicks.length - 1];
  const yScale = (value: number) => PAD.top + plotH - ((value - yLow) / (yHigh - yLow || 1)) * plotH;

  const categorical = Boolean(spec.categories) && spec.type !== "scatter";
  const categories = spec.categories ?? [];
  const numericX = spec.series.flatMap((s) => s.points.map((p) => p.x)).filter((x): x is number => typeof x === "number");
  if (spec.reference?.x !== undefined) numericX.push(spec.reference.x);
  const xTicks = categorical ? [] : niceTicks(Math.min(...numericX), Math.max(...numericX));
  const xLow = xTicks[0];
  const xHigh = xTicks[xTicks.length - 1];
  const band = categorical ? plotW / Math.max(categories.length, 1) : 0;
  const xScale = (value: number | string) =>
    typeof value === "string"
      ? PAD.left + band * (categories.indexOf(value) + 0.5)
      : PAD.left + ((value - xLow) / (xHigh - xLow || 1)) * plotW;
  const color = (index: number) => SERIES[index % SERIES.length];
  const baseline = yScale(Math.max(yLow, Math.min(0, yHigh)));

  const tip = (event: React.MouseEvent, title: string, rows: Hover["rows"]) => {
    const box = (event.currentTarget as SVGElement).ownerSVGElement?.getBoundingClientRect();
    if (!box) return;
    setHover({ x: ((event.clientX - box.left) / box.width) * 100, y: ((event.clientY - box.top) / box.height) * 100, title, rows });
  };

  const marks: React.ReactNode[] = [];
  if (spec.type === "bar") {
    const groups = spec.series.length;
    const inner = Math.min(band * 0.72, groups * 44);
    const barW = Math.max(inner / groups - 2, 2);
    spec.series.forEach((series, s) => {
      series.points.forEach((point, p) => {
        const center = xScale(point.x);
        const left = center - inner / 2 + s * (barW + 2);
        const top = yScale(Math.max(point.y, 0));
        const height = Math.max(Math.abs(yScale(point.y) - baseline), 1);
        const radius = Math.min(4, barW / 2, height / 2);
        const up = point.y >= 0;
        // Rounded data end, square at the baseline.
        const d = up
          ? `M${left},${top + height} V${top + radius} Q${left},${top} ${left + radius},${top} H${left + barW - radius} Q${left + barW},${top} ${left + barW},${top + radius} V${top + height} Z`
          : `M${left},${baseline} V${baseline + height - radius} Q${left},${baseline + height} ${left + radius},${baseline + height} H${left + barW - radius} Q${left + barW},${baseline + height} ${left + barW},${baseline + height - radius} V${baseline} Z`;
        marks.push(
          <path key={`b${s}-${p}`} d={d} fill={color(s)}
            onMouseMove={(event) => tip(event, String(point.x), [{ name: series.name, value: format(point.y, spec.unit), color: color(s) }])}
            onMouseLeave={() => setHover(null)} />,
        );
      });
    });
  } else if (spec.type === "line") {
    spec.series.forEach((series, s) => {
      const sorted = categorical ? series.points : [...series.points].sort((a, b) => Number(a.x) - Number(b.x));
      const d = sorted.map((p, i) => `${i ? "L" : "M"}${xScale(p.x)},${yScale(p.y)}`).join(" ");
      marks.push(<path key={`l${s}`} d={d} fill="none" stroke={color(s)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />);
      sorted.forEach((p, i) =>
        marks.push(<circle key={`l${s}-${i}`} cx={xScale(p.x)} cy={yScale(p.y)} r={3.5} fill={color(s)} stroke="#fff" strokeWidth={2} />),
      );
    });
    // Crosshair targets: one column per x value.
    const xs = [...new Set(spec.series.flatMap((s) => s.points.map((p) => p.x)))];
    xs.forEach((x, i) => {
      const cx = xScale(x);
      const width = categorical ? band : plotW / Math.max(xs.length, 1);
      marks.push(
        <rect key={`h${i}`} x={cx - width / 2} y={PAD.top} width={width} height={plotH} fill="transparent"
          onMouseMove={(event) => tip(event, String(x), spec.series.flatMap((s, si) =>
            s.points.filter((p) => p.x === x).map((p) => ({ name: s.name, value: format(p.y, spec.unit), color: color(si) }))))}
          onMouseLeave={() => setHover(null)} />,
      );
    });
  } else {
    spec.series.forEach((series, s) => {
      series.points.forEach((point, p) => {
        const cx = xScale(point.x);
        const cy = yScale(point.y);
        marks.push(
          <g key={`s${s}-${p}`}>
            <circle cx={cx} cy={cy} r={6} fill={color(s)} stroke="#fff" strokeWidth={2} />
            {point.label ? (
              <text x={cx + 9} y={cy - 8} className="chart-label">{point.label}</text>
            ) : null}
            <circle cx={cx} cy={cy} r={14} fill="transparent"
              onMouseMove={(event) => tip(event, point.label ?? series.name, [
                { name: spec.xLabel ?? "x", value: format(Number(point.x)), color: color(s) },
                { name: spec.yLabel ?? "y", value: format(point.y, spec.unit), color: color(s) },
              ])}
              onMouseLeave={() => setHover(null)} />
          </g>,
        );
      });
    });
  }

  const legend = spec.series.length >= 2;
  return (
    <figure className="chart-block">
      <div className="chart-block__head">
        {spec.title ? <figcaption className="chart-block__title">{spec.title}</figcaption> : <span />}
        <button type="button" className="chart-block__toggle" onClick={() => setTable((value) => !value)}>
          {table ? "Biểu đồ" : "Bảng"}
        </button>
      </div>
      {table ? (
        <ChartTable spec={spec} />
      ) : (
        <div className="chart-block__plot">
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={spec.title ?? "Biểu đồ"}>
            {yTicks.filter((t) => t >= yLow && t <= yHigh).map((tick) => (
              <g key={`y${tick}`}>
                <line x1={PAD.left} x2={W - PAD.right} y1={yScale(tick)} y2={yScale(tick)} className="chart-grid" />
                <text x={PAD.left - 8} y={yScale(tick) + 4} textAnchor="end" className="chart-tick">{format(tick)}</text>
              </g>
            ))}
            {categorical
              ? categories.map((category) => (
                  <text key={category} x={xScale(category)} y={H - PAD.bottom + 18} textAnchor="middle" className="chart-tick">
                    {category.length > 18 ? `${category.slice(0, 17)}…` : category}
                  </text>
                ))
              : xTicks.map((tick) => (
                  <g key={`x${tick}`}>
                    <line x1={xScale(tick)} x2={xScale(tick)} y1={PAD.top} y2={PAD.top + plotH} className="chart-grid" />
                    <text x={xScale(tick)} y={H - PAD.bottom + 18} textAnchor="middle" className="chart-tick">{format(tick)}</text>
                  </g>
                ))}
            {spec.reference?.y !== undefined ? (
              <line x1={PAD.left} x2={W - PAD.right} y1={yScale(spec.reference.y)} y2={yScale(spec.reference.y)} className="chart-reference" />
            ) : null}
            {spec.reference?.x !== undefined && !categorical ? (
              <line x1={xScale(spec.reference.x)} x2={xScale(spec.reference.x)} y1={PAD.top} y2={PAD.top + plotH} className="chart-reference" />
            ) : null}
            <line x1={PAD.left} x2={W - PAD.right} y1={baseline} y2={baseline} className="chart-axis" />
            {marks}
            {spec.xLabel ? <text x={PAD.left + plotW / 2} y={H - 10} textAnchor="middle" className="chart-axis-label">{spec.xLabel}</text> : null}
            {spec.yLabel ? (
              <text transform={`translate(14 ${PAD.top + plotH / 2}) rotate(-90)`} textAnchor="middle" className="chart-axis-label">
                {spec.yLabel}{spec.unit && !spec.yLabel.includes(spec.unit) ? ` (${spec.unit})` : ""}
              </text>
            ) : null}
          </svg>
          {hover ? (
            <div className="chart-tooltip" style={{ left: `${hover.x}%`, top: `${hover.y}%` }}>
              <strong>{hover.title}</strong>
              {hover.rows.map((row) => (
                <span key={row.name}>
                  <i style={{ background: row.color }} />
                  {row.name}
                  <b>{row.value}</b>
                </span>
              ))}
            </div>
          ) : null}
        </div>
      )}
      {legend && !table ? (
        <div className="chart-legend">
          {spec.series.map((series, index) => (
            <span key={series.name}><i style={{ background: color(index) }} />{series.name}</span>
          ))}
        </div>
      ) : null}
      {spec.note ? <p className="chart-block__note">{spec.note}</p> : null}
    </figure>
  );
}

function ChartTable({ spec }: { spec: ChartSpec }) {
  if (spec.type !== "scatter" && spec.categories) {
    return (
      <div className="markdown-table-wrap">
        <table className="markdown-table">
          <thead>
            <tr><th>{spec.xLabel ?? ""}</th>{spec.series.map((s) => <th key={s.name}>{s.name}</th>)}</tr>
          </thead>
          <tbody>
            {spec.categories.map((category) => (
              <tr key={category}>
                <td>{category}</td>
                {spec.series.map((s) => {
                  const point = s.points.find((p) => p.x === category);
                  return <td key={s.name}>{point ? format(point.y, spec.unit) : "—"}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <div className="markdown-table-wrap">
      <table className="markdown-table">
        <thead>
          <tr><th>Chuỗi</th><th>Nhãn</th><th>{spec.xLabel ?? "x"}</th><th>{spec.yLabel ?? "y"}</th></tr>
        </thead>
        <tbody>
          {spec.series.flatMap((s) => s.points.map((p, i) => (
            <tr key={`${s.name}-${i}`}>
              <td>{s.name}</td><td>{p.label ?? ""}</td><td>{String(p.x)}</td><td>{format(p.y, spec.unit)}</td>
            </tr>
          )))}
        </tbody>
      </table>
    </div>
  );
}
