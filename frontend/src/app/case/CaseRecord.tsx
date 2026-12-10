import { useState } from "react";
import {
  Card as Panel, Drawer, FileChip, Flag, Id, KeyValue, Missing, PlainText, Seg, Situation, Table, Tabs, Timeline, format,
} from "../../design-system";
import { ItemsTable } from "./views/Decisions";
import { fileHref } from "./api";
import { currentPo, currentRfq, defaultTab, incoterm, issueText, supplierName, type RecordTab } from "./model";
import type { CaseDetail, Quote } from "./types";

const TABS: Array<{ key: RecordTab; label: string }> = [
  { key: "request", label: "Request" },
  { key: "rfq", label: "RFQ" },
  { key: "quotes", label: "Quotes" },
  { key: "comparison", label: "Comparison" },
  { key: "po", label: "Purchase order" },
  { key: "follow", label: "Follow-ups" },
  { key: "timeline", label: "Timeline" },
  { key: "agent", label: "Agent’s work" },
  { key: "cost", label: "AI cost" },
];

const decided = (a: { decided_by: string; decided_at: string } | null, now: Date) =>
  a ? `by ${a.decided_by} · ${format.day(a.decided_at, now)} · ${format.time(a.decided_at)}` : "—";

/** What happened, on demand, in one panel with nine sections (§6.6, REF-01…10). */
export function CaseRecord({ detail, onClose, now = new Date() }: { detail: CaseDetail; onClose: () => void; now?: Date }) {
  const [tab, setTab] = useState<RecordTab>(defaultTab(detail));
  return (
    <Drawer
      label="Case record"
      title="Case record"
      subtitle={`${detail.case.case_id} · what happened`}
      width={600}
      onClose={onClose}
      toolbar={
        <div style={{ alignSelf: "flex-start" }}>
          <Tabs label="Sections" value={tab} onChange={setTab} items={TABS} wrap />
        </div>
      }
    >
      {tab === "request" && <RequestSection detail={detail} />}
      {tab === "rfq" && <RfqSection detail={detail} now={now} />}
      {tab === "quotes" && <QuotesSection detail={detail} now={now} />}
      {tab === "comparison" && <ComparisonSection detail={detail} now={now} />}
      {tab === "po" && <PoSection detail={detail} now={now} />}
      {tab === "follow" && <FollowSection detail={detail} now={now} />}
      {tab === "timeline" && <TimelineSection detail={detail} now={now} />}
      {tab === "agent" && <AgentSection detail={detail} />}
      {tab === "cost" && <CostSection detail={detail} />}
    </Drawer>
  );
}

const Empty = ({ children }: { children: string }) => <p className="qx-meta" style={{ fontSize: 13, margin: 0 }}>{children}</p>;

function RequestSection({ detail }: { detail: CaseDetail }) {
  const r = detail.case.purchase_request;
  const meta = detail.case.inbound?.metadata ?? {};
  return (
    <>
      <KeyValue
        items={[
          { label: "Request ID", value: r.request_id ? <Id ink>{r.request_id}</Id> : <Missing>—</Missing> },
          { label: "Requester", value: [r.requester, r.department].filter(Boolean).join(" · ") || <Missing>unknown</Missing> },
          {
            label: "Requester email",
            value: meta.from ? (
              <>
                <Id ink>{meta.from}</Id>
                {meta.forwarded_by && ` · Forwarded by ${meta.forwarded_by}`}
              </>
            ) : (
              <Missing>unknown</Missing>
            ),
          },
          { label: "Deliver to", value: `${r.delivery_site ?? "—"} · required ${r.required_by ? format.day(r.required_by) : "—"}` },
          { label: "Requisition", value: r.requisition_approval.toLowerCase().replace(/^./, (c) => c.toUpperCase()) },
          { label: "Contract", value: r.contract_reference ?? "—" },
          { label: "Source", value: detail.case.inbound?.file_name ?? r.source_format },
        ]}
      />
      <div className="qx-quote qx-col" style={{ gap: 4 }}>
        <span className="qx-label">What the agent decided, and why</span>
        <span>
          {detail.case.decision.action.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase())}
          {detail.case.decision.reasons.length ? `: ${detail.case.decision.reasons.join(" ")}` : ""}
        </span>
      </div>
      {r.security_flags.map((f) => (
        <Situation key={f} kind="bad">Security warning: {f}</Situation>
      ))}
      <ItemsTable items={r.items} />
      {r.spec_gaps.length > 0 && (
        <div className="qx-col" style={{ gap: 8 }}>
          <Flag>Missing specifications</Flag>
          <ul className="qx-notes">
            {r.spec_gaps.map((g) => (
              <li key={g}>
                <span>{g}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function RfqSection({ detail, now }: { detail: CaseDetail; now: Date }) {
  const rfq = currentRfq(detail);
  if (!rfq) return <Empty>No RFQ drafted yet.</Empty>;
  const a = detail.case.approval;
  return (
    <>
      <KeyValue
        items={[
          { label: "RFQ ID", value: <Id ink>{rfq.rfq_id}</Id> },
          { label: a?.decision === "REJECTED" ? "Rejected" : "Approved", value: decided(a, now) },
          { label: "Comment", value: a?.comment ? `“${a.comment}”` : "—" },
          { label: "Suppliers", value: rfq.supplier_ids.map((s) => supplierName(detail, s)).join(", ") },
          { label: "Deliver to", value: `${rfq.delivery_site} · required ${format.day(rfq.required_by, now)}` },
          { label: "Terms", value: `${incoterm(rfq.incoterm)} · ${rfq.currency}` },
          { label: "Answer by", value: format.day(rfq.response_deadline, now) },
        ]}
      />
      <details className="qx-quote">
        <summary style={{ cursor: "pointer", fontWeight: 500 }}>Items · {rfq.items.length}</summary>
        <div style={{ marginTop: 10 }}>
          <ItemsTable items={rfq.items} />
        </div>
      </details>
      <details open className="qx-quote">
        <summary style={{ cursor: "pointer", fontWeight: 500 }}>{a?.decision === "APPROVED" ? "Message sent" : "Message"}</summary>
        <div style={{ marginTop: 10 }}>
          <PlainText>{detail.outgoing.rfq?.body ?? rfq.message_body}</PlainText>
        </div>
      </details>
    </>
  );
}

const QUOTE_STATUS: Record<Quote["status"], { kind: "done" | "bad" | "off"; word: string }> = {
  VALID: { kind: "done", word: "Valid" },
  EXTRACTION_FAILED: { kind: "bad", word: "Could not be read" },
  DECLINED: { kind: "off", word: "Declined to quote" },
};

const origin = (q: Quote) => (q.source === "FORWARDED" ? `Forwarded by ${q.added_by}` : q.source === "ENTERED" ? `Added by ${q.added_by}` : "Email");

function QuotesSection({ detail, now }: { detail: CaseDetail; now: Date }) {
  const rfq = currentRfq(detail);
  const quotes = detail.case.quotes;
  if (!quotes.length) return <Empty>No replies yet.</Empty>;
  const invited = rfq?.supplier_ids ?? [];
  const replied = invited.filter((id) => quotes.some((q) => q.supplier_id === id)).length;
  const rows = detail.case.comparison?.rows ?? [];
  return (
    <>
      {invited.length > 0 && (
        <div className="qx-row" style={{ gap: 12 }}>
          <span style={{ width: 120 }}>
            <Seg parts={invited.map((_, i) => ({ kind: i < replied ? ("on" as const) : ("rest" as const) }))} />
          </span>
          <b>{replied} of {invited.length} replied</b>
        </div>
      )}
      {[...quotes].reverse().map((q) => {
        const row = rows.find((r) => r.supplier_id === q.supplier_id);
        const s = QUOTE_STATUS[q.status];
        const terms = [incoterm(q.incoterm), q.lead_time_days != null ? format.leadTime(q.lead_time_days) : null, q.payment_terms].filter((x) => x && x !== "—");
        const prices = q.items.filter((i) => i.price != null).map((i) => `${format.money(i.price)} per ${i.price_per_quantity !== 1 ? `${format.count(i.price_per_quantity)} ` : ""}${i.unit_raw ?? i.unit ?? "unit"}`);
        return (
          <Panel key={q.quote_id} className="qx-col" style={{ gap: 8, padding: "16px 18px" }}>
            <div className="qx-row qx-between">
              <b>{supplierName(detail, q.supplier_id)}</b>
              <b className="qx-num">{row?.total != null ? format.money(row.total, row.currency) : "—"}</b>
            </div>
            <div className="qx-row qx-meta" style={{ gap: 12, flexWrap: "wrap" }}>
              <Situation kind={s.kind}>{s.word}</Situation>
              <span>{origin(q)} · {format.day(q.received_at, now)} · {format.time(q.received_at)}</span>
            </div>
            {(prices.length > 0 || terms.length > 0) && <span className="qx-meta">{[...prices, ...terms].join(" · ")}</span>}
            {q.issues.length > 0 && (
              <ul className="qx-notes">
                {q.issues.map((i) => (
                  <li key={i.flag}>
                    <span>{issueText(i)}</span>
                  </li>
                ))}
              </ul>
            )}
            {q.error && <span className="qx-meta">Reading error: {q.error}. The original is kept.</span>}
            <details>
              <summary className="qx-meta" style={{ cursor: "pointer" }}>{q.source === "ENTERED" ? "What was entered" : "Original email"}</summary>
              <div style={{ marginTop: 8 }}>
                <PlainText well>{q.payload.body}</PlainText>
              </div>
            </details>
          </Panel>
        );
      })}
    </>
  );
}

function ComparisonSection({ detail, now }: { detail: CaseDetail; now: Date }) {
  const cmp = detail.case.comparison;
  if (!cmp) return <Empty>The comparison starts with the first valid quote.</Empty>;
  const sel = detail.case.selection;
  const rows = [...cmp.rows].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
  const files = detail.files.filter((f) => !/^PO-/i.test(f));
  return (
    <>
      <div className="qx-quote qx-col" style={{ gap: 4 }}>
        <b>
          {cmp.status === "FINAL" ? "Final" : "Draft · updates with each quote"}
          {sel && ` · ${supplierName(detail, sel.supplier_id)} chosen${sel.rank ? ` · rank ${sel.rank}` : ""}`}
        </b>
        {sel && (
          <span className="qx-meta">
            By {sel.selected_by} · {format.day(sel.selected_at, now)} · {format.time(sel.selected_at)}
            {sel.reason && ` · “${sel.reason}”`}
          </span>
        )}
      </div>
      <span className="qx-meta">Weights: price {Math.round(cmp.weights.price * 100)}% · lead time {Math.round(cmp.weights.lead_time * 100)}%</span>
      <Table
        caption="Comparison"
        rows={rows}
        rowKey={(r) => r.supplier_id}
        columns={[
          { key: "r", header: "Rank", cell: (r) => r.rank ?? <span className="qx-meta">—</span> },
          {
            key: "s",
            header: "Supplier",
            cell: (r) => (
              <>
                <span className="k" style={{ color: "var(--ink)", fontWeight: 500 }}>{r.supplier_name}</span>
                {sel?.supplier_id === r.supplier_id && <span className="qx-meta" style={{ display: "block" }}>Chosen</span>}
                {!r.comparable && <span className="qx-meta" style={{ display: "block" }}>{r.reasons.map(issueText).join("; ")}</span>}
              </>
            ),
          },
          { key: "t", header: `Total ${cmp.currency}`, numeric: true, cell: (r) => format.money(r.total) },
          { key: "l", header: "Lead", numeric: true, cell: (r) => format.leadTime(r.lead_time_days) },
          { key: "c", header: "Score", numeric: true, cell: (r) => format.score(r.score) },
        ]}
      />
      <p className="qx-meta" style={{ margin: 0 }}>{cmp.summary}</p>
      {files.length > 0 && (
        <div className="qx-row" style={{ gap: 8, flexWrap: "wrap" }}>
          {files.map((f) => (
            <FileChip key={f} name={f} href={fileHref(detail.case.case_id, f)} compact />
          ))}
        </div>
      )}
    </>
  );
}

function PoSection({ detail, now }: { detail: CaseDetail; now: Date }) {
  const po = currentPo(detail);
  if (!po) return <Empty>No purchase order drafted yet.</Empty>;
  const a = detail.case.po_approval;
  const files = detail.files.filter((f) => /^PO-/i.test(f));
  return (
    <>
      <KeyValue
        items={[
          { label: "PO number", value: <Id ink>{po.po_number}</Id> },
          { label: a?.decision === "REJECTED" ? "Rejected" : "Approved", value: decided(a, now) },
          { label: "Comment", value: a?.comment ? `“${a.comment}”` : "—" },
          { label: "Supplier", value: `${po.supplier_name} · ${po.supplier_email}` },
          { label: "Deliver to", value: `${po.delivery_site} · required ${format.day(po.required_by, now)}` },
          { label: "Terms", value: [po.incoterm, po.payment_terms, po.lead_time_days != null ? format.leadTime(po.lead_time_days) : null].filter(Boolean).join(" · ") || "—" },
          { label: "Cost center", value: po.cost_center ?? "—" },
          { label: "Total", value: <b>{format.money(po.total, po.currency)}</b> },
        ]}
      />
      {files.length > 0 && (
        <div className="qx-row" style={{ gap: 8 }}>
          {files.map((f) => (
            <FileChip key={f} name={f} href={fileHref(detail.case.case_id, f)} compact />
          ))}
        </div>
      )}
      <details className="qx-quote">
        <summary style={{ cursor: "pointer", fontWeight: 500 }}>{a?.decision === "APPROVED" ? "Message sent" : "Message"}</summary>
        <div style={{ marginTop: 10 }}>
          <PlainText>{detail.outgoing.po?.body ?? ""}</PlainText>
        </div>
      </details>
    </>
  );
}

const FOLLOW: Record<string, { kind: "done" | "you" | "off"; word: string }> = {
  APPLIED: { kind: "done", word: "Applied" },
  NEEDS_BUYER: { kind: "you", word: "Needs you" },
  RECORDED: { kind: "off", word: "Recorded" },
};

function FollowSection({ detail, now }: { detail: CaseDetail; now: Date }) {
  const list = detail.case.follow_ups;
  if (!list.length) return <Empty>No follow-ups: the requester has not written again.</Empty>;
  return (
    <>
      {[...list].reverse().map((f, i) => (
        <Panel key={`${f.at}-${i}`} className="qx-col" style={{ gap: 8, padding: "16px 18px" }}>
          <div className="qx-row qx-between">
            <b>{f.kind.charAt(0) + f.kind.slice(1).toLowerCase()}</b>
            {f.status === "NEEDS_BUYER" ? <Flag>Needs you</Flag> : <Situation kind={FOLLOW[f.status].kind}>{FOLLOW[f.status].word}</Situation>}
          </div>
          <span className="qx-meta">{format.day(f.at, now)} · {format.time(f.at)}</span>
          <span>{f.summary}</span>
          {(f.changes.length > 0 || f.rejected_changes.length > 0) && (
            <dl className="qx-kv" style={{ gridTemplateColumns: "110px minmax(0, 1fr)" }}>
              {f.changes.map((c, j) => (
                <ChangeRow key={j} label="Changed" value={`${c.field}${c.item ? `, item ${c.item}` : ""}: ${String(c.old ?? "—")} → ${String(c.new ?? "—")}`} />
              ))}
              {f.rejected_changes.map((r, j) => (
                <ChangeRow key={`n${j}`} label="Not applied" value={r} />
              ))}
            </dl>
          )}
          {f.detail && <span className="qx-meta">{f.detail}</span>}
        </Panel>
      ))}
    </>
  );
}

function ChangeRow({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </>
  );
}

function TimelineSection({ detail, now }: { detail: CaseDetail; now: Date }) {
  const who = { agent: "Agent", supplier: "Supplier", requester: "Requester", member: "" } as const;
  return (
    <Timeline
      events={[...detail.timeline].reverse().map((e, i) => ({
        key: `${e.at}-${i}`,
        when: format.time(e.at),
        mark: e.problem ? "bad" : e.decision ? "you" : e.who === "supplier" || e.who === "requester" ? "hollow" : "agent",
        title: <span style={{ color: e.problem ? "var(--error)" : undefined }}>{e.text}</span>,
        detail: [e.detail, `${format.day(e.at, now)} · ${who[e.who] || e.actor}`].filter(Boolean).join(" · "),
      }))}
    />
  );
}

function AgentSection({ detail }: { detail: CaseDetail }) {
  const steps = detail.case.agent_trajectory;
  return (
    <>
      <span className="qx-meta">Internal · diagnostic</span>
      {detail.case.agent_note && (
        <div className="qx-quote qx-col" style={{ gap: 4 }}>
          <span className="qx-label">Agent’s note</span>
          <span>{detail.case.agent_note}</span>
        </div>
      )}
      {steps.length ? (
        <Table
          caption="Agent's steps"
          rows={steps}
          rowKey={(_, i) => String(i)}
          columns={[
            { key: "t", header: "Time", cell: (s) => <Id>{format.time(s.at)}</Id>, width: "14%" },
            { key: "o", header: "Tool", cell: (s) => <Id ink>{s.tool}</Id>, width: "26%" },
            {
              key: "r",
              header: "Result",
              cell: (s) => {
                const text = String(typeof s.output === "string" ? s.output : JSON.stringify(s.output)).slice(0, 220);
                return s.is_error ? <Situation kind="bad">Error: {text}</Situation> : text;
              },
            },
          ]}
        />
      ) : (
        <Empty>No agent steps recorded.</Empty>
      )}
    </>
  );
}

function CostSection({ detail }: { detail: CaseDetail }) {
  const cost = detail.cost;
  return (
    <>
      <span className="qx-meta">Internal · operator</span>
      <div className="qx-row" style={{ gap: 28 }}>
        <div className="qx-col" style={{ gap: 0 }}>
          <span className="qx-amt" style={{ fontSize: 40 }}>{format.aiCost(cost.cost_usd)}</span>
          <span className="qx-meta">this case</span>
        </div>
        <div className="qx-col" style={{ gap: 0 }}>
          <span className="qx-fig">{format.count(cost.calls)}</span>
          <span className="qx-meta">calls</span>
        </div>
        <div className="qx-col" style={{ gap: 0 }}>
          <span className="qx-fig">{format.count(cost.input_tokens + cost.output_tokens)}</span>
          <span className="qx-meta">tokens</span>
        </div>
      </div>
      <Table
        caption="AI cost by purpose"
        rows={Object.entries(cost.by_purpose)}
        rowKey={([k]) => k}
        empty="No AI calls recorded for this case."
        columns={[
          { key: "p", header: "Purpose", cell: ([k]) => k.replace(/_/g, " ") },
          { key: "c", header: "Calls", numeric: true, cell: ([, v]) => v.calls },
          { key: "u", header: "USD", numeric: true, cell: ([, v]) => format.aiCost(v.cost_usd) },
        ]}
      />
    </>
  );
}
