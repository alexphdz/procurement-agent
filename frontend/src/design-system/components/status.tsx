import type { ReactNode } from "react";
import { cx } from "../cx";

/** The one-word summary of a case (spec §3.3), in priority order. */
export type SituationKind = "you" | "check" | "work" | "wait" | "done" | "off" | "bad";

const SITUATION_CLASS: Record<SituationKind, string> = {
  you: "qx-sit--you",
  check: "qx-sit--check",
  work: "qx-sit--work",
  wait: "qx-sit--wait",
  done: "",
  off: "qx-sit--off",
  bad: "qx-sit--bad",
};

/** Four sweeping dots: the agent working, inline. */
export function Strip() {
  return (
    <span className="qx-strip" aria-hidden="true">
      <i /><i /><i /><i />
    </span>
  );
}

interface SituationProps {
  kind: SituationKind;
  /** The word: "Your turn", "Check", "Agent: reading the quote", "In progress", "Closed · sent"… */
  children: ReactNode;
}

/** Shape first and a word always; exactly one per case. */
export function Situation({ kind, children }: SituationProps) {
  return (
    <span className={cx("qx-sit", SITUATION_CLASS[kind])}>
      {kind === "work" && <Strip />}
      {children}
    </span>
  );
}

/** Instrument state marks (8px shape + word). */
export type StateKind = "done" | "you" | "work" | "wait" | "missing" | "warn" | "error" | "info" | "neutral";

interface StateMarkProps {
  kind: StateKind;
  children: ReactNode;
  /** For "work": add the live three-dot pulse. */
  live?: boolean;
}

export function StateMark({ kind, children, live }: StateMarkProps) {
  return (
    <span className={cx("q-state", `q-state--${kind}`)}>
      {children}
      {live && kind === "work" && <Pulse />}
    </span>
  );
}

/** The processing pulse: three dots. Stops under reduced motion. */
export function Pulse() {
  return (
    <span className="q-pulse" aria-hidden="true">
      <i /><i /><i />
    </span>
  );
}

/** A warning at the datum it concerns: hollow amber square and words. Never a filled block. */
export function Flag({ children }: { children: ReactNode }) {
  return <span className="qx-flag">{children}</span>;
}

export interface Note {
  /** Short bold lead: "Tight date." */
  title?: string;
  text: ReactNode;
}

interface NotesProps {
  notes: Note[];
  /** Heading that counts them; defaults to "N things to know before you approve". */
  heading?: string;
}

/** The same warnings gathered directly above the decision button. Renders nothing when empty. */
export function Notes({ notes, heading }: NotesProps) {
  if (!notes.length) return null;
  const title = heading ?? `${notes.length} ${notes.length === 1 ? "thing" : "things"} to know before you approve`;
  return (
    <div className="qx-col" style={{ gap: 8 }}>
      <span className="qx-flag" style={{ fontSize: 13 }}>{title}</span>
      <ul className="qx-notes">
        {notes.map((note, i) => (
          <li key={i}>
            <span>
              {note.title && <b>{note.title} </b>}
              {note.text}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
