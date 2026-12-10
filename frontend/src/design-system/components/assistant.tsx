import type { ReactNode } from "react";
import { AgentField } from "./agent";
import { Situation, type SituationKind } from "./status";

/** The buyer's message. */
export function Bubble({ children }: { children: ReactNode }) {
  return <div className="qx-bub">{children}</div>;
}

/** The agent's answer: plain text under a small resolved field and the time. */
export function Answer({ time, children, failed }: { time: string; children: ReactNode; failed?: boolean }) {
  return (
    <div className="qx-col" style={{ gap: 6 }}>
      <div className="qx-row" style={{ gap: 8 }}>
        <AgentField state={failed ? "fail" : "done"} />
        <span className="qx-age">{time}</span>
      </div>
      <div className="qx-ans" style={failed ? { color: "var(--error)" } : undefined}>{children}</div>
    </div>
  );
}

/** A proposal's lifecycle (spec §4.6). */
export type ProposalStatus = "pending" | "running" | "done" | "failed" | "cancelled" | "expired";

const STATUS: Record<ProposalStatus, { kind: SituationKind; word: string }> = {
  pending: { kind: "you", word: "Pending" },
  running: { kind: "work", word: "Running" },
  done: { kind: "done", word: "Done" },
  failed: { kind: "bad", word: "Failed" },
  cancelled: { kind: "off", word: "Cancelled" },
  expired: { kind: "off", word: "Expired" },
};

interface ProposalCardProps {
  /** "Proposed action" or "Decision · Approve the PO". */
  heading: string;
  status: ProposalStatus;
  /** The case it acts on (a link). */
  caseLink?: ReactNode;
  /** Exactly what will happen, written by code. */
  summary: ReactNode;
  /** The exact content of a decision card, when there is one. */
  children?: ReactNode;
  /** Shown only while pending: the confirm button and Cancel / Not now. */
  actions?: ReactNode;
}

/** A proposed action or a decision card. Nothing changes until the buyer confirms. */
export function ProposalCard({ heading, status, caseLink, summary, children, actions }: ProposalCardProps) {
  const s = STATUS[status];
  const closed = status === "expired" || status === "cancelled";
  return (
    <div className="qx-pcard" style={closed ? { borderColor: "var(--border-strong)" } : undefined}>
      <div className="qx-row qx-between">
        <span className="qx-label">
          {heading}
          {caseLink && <> · {caseLink}</>}
        </span>
        <Situation kind={s.kind}>{s.word}</Situation>
      </div>
      {status === "expired" ? (
        <span className="qx-meta" style={{ fontSize: 13 }}>Expired — the draft changed. Open the case to see the current one.</span>
      ) : (
        <b style={{ fontWeight: 500 }}>{summary}</b>
      )}
      {status !== "expired" && children}
      {status === "pending" && actions && <div className="qx-row" style={{ gap: 8, flexWrap: "wrap" }}>{actions}</div>}
    </div>
  );
}
