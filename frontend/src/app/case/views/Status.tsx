import { Button, Id, Tile, FileChip, format } from "../../../design-system";
import { ActionBar, Headline, OneColumn, RecordButton, SoFar, TwoColumns } from "../parts";
import { checkNotes, currentPo, lastQuestions } from "../model";
import type { CaseDetail, FollowUp } from "../types";
import { fileHref } from "../api";
import type { Dialog } from "../dialogs";

export interface ViewProps {
  detail: CaseDetail;
  now: Date;
  refresh: () => void;
  open: (dialog: Dialog) => void;
  openRecord: () => void;
}

/** A: the agent is on it (CASE-01, 07, 10, 13, 16, 18). No decision while it lasts. */
export function Working({ detail }: ViewProps) {
  return (
    <OneColumn>
      <Headline
        agent="work"
        title={detail.card.status}
        lede="Usually under a minute. Decisions and other actions come back when it finishes. This screen updates by itself."
      />
      <SoFar events={detail.timeline} />
    </OneColumn>
  );
}

/** D: questions sent, waiting for the requester (CASE-03). */
export function QuestionsSent({ detail, now, open }: ViewProps) {
  const q = lastQuestions(detail);
  return (
    <OneColumn>
      <Headline
        agent="wait"
        title="Waiting for the requester’s answer"
        lede={
          <>
            Questions sent to <Id ink>{q?.to ?? "the requester"}</Id>
            {q?.sent_at && ` · ${format.day(q.sent_at, now)} · ${format.time(q.sent_at)}`}
            {q?.approved_by && ` · approved by ${q.approved_by}`}. When they reply by email, the agent continues by itself.
          </>
        }
      />
      {q && (
        <details className="qx-quote">
          <summary style={{ cursor: "pointer", fontWeight: 500 }}>Sent email</summary>
          <pre className="qx-plain" style={{ marginTop: 10 }}>{q.body}</pre>
        </details>
      )}
      {detail.can_correct && (
        <ActionBar note="Answer arrived by phone or in person? Type it in.">
          <Button onClick={() => open("correct")}>Correct the request</Button>
        </ActionBar>
      )}
    </OneColumn>
  );
}

const FLAG: Record<string, string> = {
  QUOTES_INSUFFICIENT: "Check",
  RFQ_DRAFTING: "Check · agent stopped",
};

/** G: stuck, failed or something to review (CASE-04, 05, 08, 14, 21, 22). */
export function Check({ detail, now, open }: ViewProps) {
  const state = detail.case.state;
  const followUps = detail.case.follow_ups.filter((f) => f.status === "NEEDS_BUYER");
  const failed = detail.timeline.some((e) => e.problem && (e.text.includes("failed") || e.text.includes("stopped")));
  const flag = followUps.length ? "Check · follow-up to review" : FLAG[state] ?? (failed ? "Check · agent failure" : "Check");
  const body = (
    <>
      <Headline agent="fail" flag={flag} title={detail.card.status} notes={checkNotes(detail)} />
      <ActionBar
        note={
          detail.can_correct
            ? state === "INTAKE_DONE" && detail.case.decision.action === "HOLD_FOR_APPROVAL"
              ? "Marking it approved needs who approved it and how."
              : "Paste the answer or attach a corrected file."
            : detail.can_invite
              ? "Inviting reopens reception. Adding a quote redoes the comparison."
              : undefined
        }
      >
        {detail.can_correct && <Button onClick={() => open("correct")}>Correct the request</Button>}
        {detail.can_invite && <Button onClick={() => open("invite")}>Invite more suppliers</Button>}
        {detail.can_add_quote && <Button onClick={() => open("addQuote")}>Add a quote</Button>}
      </ActionBar>
    </>
  );
  if (!followUps.length) return <OneColumn>{body}</OneColumn>;
  return <TwoColumns main={body} side={followUps.map((f) => <FollowUpCard key={f.at} followUp={f} now={now} />)} />;
}

function FollowUpCard({ followUp, now }: { followUp: FollowUp; now: Date }) {
  return (
    <section className="qx-card qx-col" style={{ padding: "20px 22px", gap: 12 }}>
      <div className="qx-row qx-between">
        <h2 className="qx-h3">Follow-up · {followUp.kind.toLowerCase()}</h2>
        <span className="qx-flag">Needs you</span>
      </div>
      <span className="qx-meta">
        From {followUp.source} · {format.day(followUp.at, now)} · {format.time(followUp.at)}
      </span>
      <dl className="qx-kv" style={{ gridTemplateColumns: "100px minmax(0, 1fr)" }}>
        <dt>Asked</dt>
        <dd>{followUp.summary}</dd>
        {followUp.changes.map((c, i) => (
          <FragmentRow key={i} label="Change" value={`${c.field}${c.item ? `, item ${c.item}` : ""}: ${String(c.old ?? "—")} → ${String(c.new ?? "—")}`} />
        ))}
        {followUp.rejected_changes.map((r, i) => (
          <FragmentRow key={`r${i}`} label="Not applied" value={r} />
        ))}
      </dl>
      {followUp.detail && <span className="qx-meta">{followUp.detail}</span>}
    </section>
  );
}

function FragmentRow({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </>
  );
}

/** Done: sent, rejected or cancelled (CASE-06, 11, 19, 20). Nothing else can be decided. */
export function Closed({ detail, now, openRecord }: ViewProps) {
  const c = detail.case;
  const po = currentPo(detail);
  let lede: string;
  if (c.state === "PO_SENT" && po && c.po_approval) {
    lede = `${po.po_number} for ${format.money(po.total, po.currency)} · approved by ${c.po_approval.decided_by} · ${format.day(c.po_approval.decided_at, now)} · ${format.time(c.po_approval.decided_at)}. The documents went attached.`;
  } else if ((c.state === "RFQ_REJECTED" || c.state === "PO_REJECTED") && (c.po_approval ?? c.approval)) {
    const a = c.state === "PO_REJECTED" ? c.po_approval! : c.approval!;
    lede = `Rejected by ${a.decided_by} · ${format.day(a.decided_at, now)} · ${format.time(a.decided_at)}.${a.comment ? ` “${a.comment}”` : ""} Nothing was sent${c.state === "PO_REJECTED" ? " to the supplier" : " to suppliers"}.`;
  } else {
    lede = (c.decision.reasons ?? []).join(" ") || "The agent closed the case.";
  }
  const poFiles = detail.files.filter((f) => /^PO-/i.test(f));
  return (
    <OneColumn>
      <Headline agent="done" title={c.state === "PO_SENT" && po ? `PO sent to ${po.supplier_name}` : detail.card.status} lede={lede} />
      {c.state === "PO_SENT" && po && (
        <section style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gap: 10 }}>
          <Tile label="Total" value={format.money(po.total, po.currency)} />
          <Tile label="Deliver to" value={po.delivery_site} note={`required ${format.day(po.required_by, now)}`} />
          <Tile label="Terms" value={[po.incoterm, po.payment_terms].filter(Boolean).join(" · ") || "—"} />
          <Tile
            label="Files"
            value={
              poFiles.length ? (
                <span className="qx-row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {poFiles.map((f) => (
                    <FileChip key={f} name={f} href={fileHref(c.case_id, f)} compact />
                  ))}
                </span>
              ) : (
                "—"
              )
            }
          />
        </section>
      )}
      <ActionBar note="This case is closed. Nothing else can be decided here.">
        <RecordButton onClick={openRecord} />
      </ActionBar>
    </OneColumn>
  );
}
