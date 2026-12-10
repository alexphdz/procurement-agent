import type { AnchorHTMLAttributes, HTMLAttributes, ReactNode } from "react";
import { cx } from "../cx";

/** The single panel that carries what the buyer acts on. Never nested in another panel. */
export function Card({ className, ...rest }: HTMLAttributes<HTMLElement>) {
  return <section className={cx("qx-card", className)} {...rest} />;
}

interface TileProps {
  label: string;
  value: ReactNode;
  /** A line under the value ("required 18 Dec"). */
  note?: ReactNode;
  /** A warning about this value (rendered as a Flag by the caller). */
  flag?: ReactNode;
}

/** A commercial term or small fact, in a grid. */
export function Tile({ label, value, note, flag }: TileProps) {
  return (
    <div className="qx-tile">
      <span className="qx-meta">{label}</span>
      <b>{value}</b>
      {note && <span className="qx-meta">{note}</span>}
      {flag}
    </div>
  );
}

interface PanelRowProps extends AnchorHTMLAttributes<HTMLAnchorElement> {
  /** "panel": a raised row in a short queue · "open": the open, ruled sibling. */
  variant?: "panel" | "open";
  href: string;
}

/** A row of a short queue (the next decisions, cases to check). The whole row is the link. */
export function PanelRow({ variant = "panel", className, ...rest }: PanelRowProps) {
  return <a className={cx(variant === "panel" ? "qx-prow" : "qx-orow", className)} {...rest} />;
}

/** Initials in a disc: the member in the rail and the menu. */
export function Avatar({ name }: { name: string }) {
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");
  return (
    <span className="qx-av" aria-hidden="true">
      {initials || "?"}
    </span>
  );
}

/** Timeline mark: an event by the agent (dot), the buyer (square), a problem (diamond), pending (hollow). */
export type TimelineMark = "agent" | "you" | "bad" | "hollow";

export interface TimelineEvent {
  key: string;
  /** "14:05", or "9 Dec" for older events. */
  when: string;
  mark: TimelineMark;
  title: ReactNode;
  detail?: ReactNode;
}

const MARK_CLASS: Record<TimelineMark, string | undefined> = { agent: undefined, you: "you", bad: "bad", hollow: "hollow" };

/** Case timeline and activity feed, newest first. */
export function Timeline({ events }: { events: TimelineEvent[] }) {
  return (
    <ol className="qx-tl">
      {events.map((e) => (
        <li key={e.key}>
          <span className="qx-age">{e.when}</span>
          <em className={MARK_CLASS[e.mark]} aria-hidden="true" />
          <div>
            <div style={{ fontWeight: 500 }}>{e.title}</div>
            {e.detail && <div className="qx-meta">{e.detail}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}
