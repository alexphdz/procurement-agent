import { useState, type ReactNode } from "react";
import { Button, Flag, Notes, Tile, format, useToast } from "../../design-system";
import type { ActivityEvent } from "../api";
import type { CaseDetail } from "./types";
import { currentRfq, incoterm } from "./model";

/** Single column, for the agent working, waiting and closed cases (CASE-01, 03, 06…). */
export function OneColumn({ children }: { children: ReactNode }) {
  return (
    <div className="qx-scroll" style={{ padding: "40px 40px 24px" }}>
      <div style={{ maxWidth: 820, display: "flex", flexDirection: "column", gap: 28 }}>{children}</div>
    </div>
  );
}

/** Review on the left, the decision (exact email + button) on the right (CASE-09, 15, 17…). */
export function TwoColumns({ main, side, sideWidth = 480 }: { main: ReactNode; side: ReactNode; sideWidth?: number }) {
  return (
    <div className="qx-two" style={{ flex: 1, minHeight: 0, display: "grid", gridTemplateColumns: `minmax(0, 1fr) ${sideWidth}px`, gap: 48, padding: "28px 40px 24px" }}>
      <div style={{ overflow: "auto", display: "flex", flexDirection: "column", gap: 24, minWidth: 0 }}>{main}</div>
      <div style={{ display: "flex", flexDirection: "column", gap: 20, minHeight: 0, overflow: "auto" }}>{side}</div>
    </div>
  );
}

interface HeadlineProps {
  /** A word above the title ("Check · agent stopped"). */
  flag?: string;
  title: ReactNode;
  lede?: ReactNode;
  notes?: string[];
}

/** One line that opens into a plain list: label, the line, and a show/hide word (CASE-09, 15d). */
export function Fold({ label, line, show, hide, rows }: { label: string; line: ReactNode; show: string; hide: string; rows: Array<{ key: string; left: ReactNode; right: ReactNode }> }) {
  const [open, setOpen] = useState(false);
  return (
    <details open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="qx-row qx-between" style={{ cursor: "pointer", padding: "10px 0", listStyle: "none", flexWrap: "nowrap" }}>
        <span style={{ minWidth: 0 }}>
          <span className="qx-label">{label}</span> <span style={{ marginLeft: 8 }}>{line}</span>
        </span>
        <span className="qx-meta" style={{ textDecoration: "underline", flex: "none", marginLeft: 16 }}>{open ? hide : show}</span>
      </summary>
      <ul className="qx-list" style={{ borderBottom: "1px solid var(--border)" }}>
        {rows.map((r) => (
          <li key={r.key} className="qx-row qx-between" style={{ padding: "9px 0", borderTop: "1px solid var(--border)", gap: 16 }}>
            {r.left}
            {r.right}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The situation in a sentence and what it means (§6.3 A, D, G). */
export function Headline({ flag, title, lede, notes }: HeadlineProps) {
  return (
    <>
      <div className="qx-col" style={{ gap: 16, paddingTop: 16 }}>
        {flag?.includes("·") && (
          <span style={{ fontSize: 14 }}>
            <Flag>{flag}</Flag>
          </span>
        )}
        <div className="qx-col" style={{ gap: 8 }}>
          <h1 className="qx-h1" style={{ fontSize: 36, lineHeight: "42px" }}>{title}</h1>
          {lede && <p className="qx-lede" style={{ fontSize: 15, lineHeight: "22px", maxWidth: 560 }}>{lede}</p>}
        </div>
      </div>
      {notes && notes.length > 0 && (
        <ul className="qx-notes" style={{ gap: 10, fontSize: 15 }}>
          {notes.map((note) => (
            <li key={note}>
              <span>{note}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

const MARK = (e: ActivityEvent) => (e.problem ? "bad" : e.decision ? "you" : e.who === "supplier" || e.who === "requester" ? "hollow" : undefined);
const WHO: Record<ActivityEvent["who"], string> = { agent: "Agent", supplier: "Supplier", requester: "Requester", member: "" };

/** The last few events of the case, newest first ("So far"). */
export function SoFar({ events, limit = 3 }: { events: ActivityEvent[]; limit?: number }) {
  const latest = events.slice(-limit).reverse();
  if (!latest.length) return null;
  return (
    <div className="qx-col" style={{ gap: 14 }}>
      <span className="qx-label">So far</span>
      <ul className="qx-tl">
        {latest.map((e, i) => (
          <li key={`${e.at}-${i}`} style={{ gridTemplateColumns: "44px 16px 1fr" }}>
            <span className="qx-age">{format.time(e.at)}</span>
            <em className={MARK(e)} aria-hidden="true" />
            <div>
              <b style={{ fontWeight: 500, color: e.problem ? "var(--error)" : undefined }}>{e.text}</b>
              <div className="qx-meta">{[WHO[e.who] || e.actor, e.detail].filter(Boolean).join(" · ")}</div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A row of actions under a rule, with a short note. */
export function ActionBar({ children, note }: { children?: ReactNode; note?: ReactNode }) {
  return (
    <div className="qx-row" style={{ gap: 8, paddingTop: 20, borderTop: "1px solid var(--border)", flexWrap: "wrap" }}>
      {children}
      {note && <span className="qx-meta">{note}</span>}
    </div>
  );
}

/** Deliver to · Terms · Answer by (the RFQ's commercial frame). */
export function RfqTerms({ detail, now }: { detail: CaseDetail; now: Date }) {
  const rfq = currentRfq(detail);
  if (!rfq) return null;
  return (
    <section aria-label="Terms" className="qx-tiles">
      <Tile label="Deliver to" value={rfq.delivery_site} note={`required ${format.day(rfq.required_by, now)}`} />
      <Tile label="Terms" value={incoterm(rfq.incoterm)} note={`currency ${rfq.currency}`} />
      <Tile label="Answer by" value={format.day(rfq.response_deadline, now)} note={format.deadline(rfq.response_deadline, now)} />
    </section>
  );
}

/** Warnings gathered above a decision button. */
export function DecisionNotes({ notes, heading }: { notes: Array<{ title?: string; text: string }>; heading?: string }) {
  return <Notes notes={notes} heading={heading} />;
}

/**
 * Runs one buyer action: disables while it runs, confirms with a toast, refreshes the case.
 * An error (e.g. another member already decided) is shown with the server's reason.
 */
export function useAction(refresh: () => void) {
  const toast = useToast();
  const [running, setRunning] = useState<string | null>(null);
  const run = async (key: string, action: () => Promise<unknown>, done: string): Promise<boolean> => {
    setRunning(key);
    try {
      await action();
      toast.show(done);
      refresh();
      return true;
    } catch (error) {
      toast.show(error instanceof Error ? error.message : "That did not work. Try again.", { kind: "err", ms: 9000 });
      refresh();
      return false;
    } finally {
      setRunning(null);
    }
  };
  return { run, running };
}

/** The button that opens the case record. */
export function RecordButton({ onClick }: { onClick: () => void }) {
  return (
    <Button icon="history" onClick={onClick}>
      Open the case record
    </Button>
  );
}
