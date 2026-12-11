import { Fragment, type CSSProperties, type ReactNode } from "react";
import { cx } from "../cx";

// ---- Instrument readouts -------------------------------------------------------------------

interface ReadoutProps {
  value: ReactNode;
  /** Mono micro-label under the value ("RESPONSES"). */
  label?: string;
  /** Sentence label under the value, instead of the micro-label. */
  sentence?: string;
  size?: "s" | "m" | "l" | "xl";
  /** Only for counts of decisions waiting on the buyer. */
  you?: boolean;
}

/** One number leads. Use `<small>` for units and `<span className="of">` for "of 4". */
export function Readout({ value, label, sentence, size = "s", you }: ReadoutProps) {
  return (
    <div className={cx("q-read", size !== "s" && `q-read--${size}`, you && "q-read--you")}>
      <span className="q-read__v">{value}</span>
      {label && <span className="q-read__l">{label}</span>}
      {sentence && <span className="q-read__s">{sentence}</span>}
    </div>
  );
}

/** Radial tick gauge for completeness (responses, extraction), never money. */
export function Gauge({ percent, children, small }: { percent: number; children?: ReactNode; small?: boolean }) {
  const p = Math.max(0, Math.min(100, percent));
  return (
    <div className={cx("q-gauge", small && "q-gauge--s")} style={{ "--p": p } as CSSProperties} role="img" aria-label={`${Math.round(p)}%`}>
      <span className="q-gauge__v">{children ?? `${Math.round(p)}%`}</span>
    </div>
  );
}

/** Tick bar: `filled` of `total` ticks, for scores and lead time on a shared scale. */
export function TickBar({ filled, total = 20, dim, tall }: { filled: number; total?: number; dim?: boolean; tall?: boolean }) {
  const n = Math.max(0, Math.min(total, Math.round(filled)));
  return (
    <span
      className={cx("q-ticks", dim && "q-ticks--dim", tall && "q-ticks--tall")}
      style={{ "--t": total, "--n": n } as CSSProperties}
      aria-hidden="true"
    />
  );
}

// ---- App data vis ----------------------------------------------------------------------------

export type SegKind = "on" | "you" | "mid" | "work" | "rest";

/** Parts of a whole. Each part has a kind and an optional weight. */
export function Seg({ parts, tall, label }: { parts: Array<{ kind: SegKind; weight?: number }>; tall?: boolean; label?: string }) {
  return (
    <div className={cx("qx-seg", tall && "qx-seg--tall")} role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      {parts.map((part, i) => (
        <i
          key={i}
          className={part.kind === "rest" ? undefined : part.kind}
          style={part.weight && part.weight !== 1 ? ({ "--w": part.weight } as CSSProperties) : undefined}
        />
      ))}
    </div>
  );
}

export type TickKind = "you" | "chk" | "work" | "on";

/** One tick per case in a pipeline stage. */
export function PipelineTicks({ ticks }: { ticks: TickKind[] }) {
  return (
    <div className="qx-ticks" style={{ "--c": Math.max(ticks.length, 1) } as CSSProperties} aria-hidden="true">
      {ticks.map((tick, i) => (
        <i key={i} className={tick} />
      ))}
    </div>
  );
}

export interface CompareRow {
  name: string;
  /** The exact figure shown at the right ("48,720.00"). */
  figure: string;
  /** 0–100: length of the bar on the shared scale. */
  percent: number;
  /** Only the leader is ink. */
  best?: boolean;
}

/** Name, ticked bar and the exact figure; a bar never replaces the number. */
export function CompareBars({ rows }: { rows: CompareRow[] }) {
  return (
    <div className="qx-cmp">
      {rows.map((row) => (
        <Fragment key={row.name}>
          <span style={{ fontWeight: row.best ? 600 : 400 }}>{row.name}</span>
          <div className={cx("qx-cmp__bar", row.best && "best")} aria-hidden="true">
            <i style={{ "--w": `${Math.max(0, Math.min(100, row.percent))}%` } as CSSProperties} />
          </div>
          <b>{row.figure}</b>
        </Fragment>
      ))}
    </div>
  );
}

/** The one leading number of a view (a count). `you` colours it for decisions waiting on you. */
export function Big({ children, you, size }: { children: ReactNode; you?: boolean; size?: number }) {
  return (
    <span className="qx-big" style={{ color: you ? "var(--approval)" : undefined, fontSize: size }}>
      {children}
    </span>
  );
}

/** A money total with its currency (or a unit) in small type. */
export function Amount({ value, unit, size }: { value: ReactNode; unit?: string; size?: number }) {
  return (
    <span className="qx-amt" style={{ fontSize: size }}>
      {value}
      {unit && <small>{unit}</small>}
    </span>
  );
}

/** A secondary figure (a date, a count). */
export function Figure({ children, muted }: { children: ReactNode; muted?: boolean }) {
  return (
    <span className="qx-fig" style={muted ? { color: "var(--muted)" } : undefined}>
      {children}
    </span>
  );
}

// ---- Tables and facts -------------------------------------------------------------------------

export interface Column<Row> {
  key: string;
  header: ReactNode;
  cell: (row: Row, index: number) => ReactNode;
  /** Numbers align right with tabular figures. */
  numeric?: boolean;
  /** The column that names the row (ink, medium). */
  emphasis?: boolean;
  width?: string;
}

interface TableProps<Row> {
  columns: Column<Row>[];
  rows: Row[];
  rowKey: (row: Row, index: number) => string;
  /** Footer cells by column key (a total row under an ink rule). */
  footer?: Partial<Record<string, ReactNode>>;
  caption?: string;
  empty?: ReactNode;
}

/** Plain data table: hairlines, right-aligned tabular numbers, ink rule above the total. */
export function Table<Row>({ columns, rows, rowKey, footer, caption, empty }: TableProps<Row>) {
  return (
    <div className="qx-twrap">
    <table className="qx-t">
      {caption && <caption className="qx-sr">{caption}</caption>}
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c.key} scope="col" className={c.numeric ? "r" : undefined} style={{ width: c.width, textAlign: c.numeric ? "right" : undefined }}>
              {c.header}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.length === 0 && empty ? (
          <tr>
            <td colSpan={columns.length} className="qx-meta">{empty}</td>
          </tr>
        ) : (
          rows.map((row, i) => (
            <tr key={rowKey(row, i)}>
              {columns.map((c) => (
                <td key={c.key} className={cx(c.numeric && "r", c.emphasis && "k")}>
                  {c.cell(row, i)}
                </td>
              ))}
            </tr>
          ))
        )}
      </tbody>
      {footer && (
        <tfoot>
          <tr>
            {columns.map((c) => (
              <td key={c.key} className={c.numeric ? "r" : undefined}>{footer[c.key] ?? null}</td>
            ))}
          </tr>
        </tfoot>
      )}
    </table>
    </div>
  );
}

/** Label / value pairs (request facts, RFQ terms). */
export function KeyValue({ items }: { items: Array<{ label: string; value: ReactNode }> }) {
  return (
    <dl className="qx-kv">
      {items.map((item) => (
        <Fragment key={item.label}>
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

/** A value that is unknown: "missing" (or "—"), never an empty space or zero (spec §6.7). */
export function Missing({ children = "missing" }: { children?: ReactNode }) {
  return <span className="qx-miss">{children}</span>;
}

/** A monospace identifier: case, RFQ, PO, supplier IDs, addresses. */
export function Id({ children, ink }: { children: ReactNode; ink?: boolean }) {
  return <span className={cx("qx-id", ink && "qx-id--ink")}>{children}</span>;
}
