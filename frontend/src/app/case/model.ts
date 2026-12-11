// What the case screen shows for each state (spec §3.1, §6.3). Pure functions over CaseDetail.
import { format } from "../../design-system";
import type { CaseDetail, ChangeRequest, Incoterm, Quote } from "./types";

/** The "now" block (§6.3) — exactly one per case. */
export type View =
  | "working" // A: the agent is on it
  | "questions" // C: send questions to the requester
  | "questionsSent" // D
  | "approveRfq" // B
  | "quotes" // H: waiting for quotes (secondary actions)
  | "choose" // E
  | "approvePo" // F
  | "check" // G
  | "closed"; // done: sent, rejected, cancelled

const TRANSIENT = new Set(["INTAKE_DONE", "RFQ_DRAFTING", "RFQ_APPROVED", "QUOTES_CLOSED", "SUPPLIER_SELECTED", "PO_APPROVED"]);

export function view(detail: CaseDetail): View {
  const { card } = detail;
  const state = detail.case.state;
  if (card.busy) return "working";
  if (card.action === "send_questions") return "questions";
  if (card.action === "approve_rfq") return "approveRfq";
  if (card.action === "choose_supplier") return "choose";
  if (card.action === "approve_po") return "approvePo";
  if (card.column === "done") return "closed";
  if (card.attention) return "check";
  if (lastQuestions(detail)?.status === "SENT" && state === "INTAKE_DONE") return "questionsSent";
  if (state === "RFQ_SENT" || state === "RECEIVING_QUOTES") return "quotes";
  if (TRANSIENT.has(state)) return "working";
  return "check";
}

export const lastQuestions = (detail: CaseDetail) => detail.case.questions.at(-1) ?? null;
export const currentRfq = (detail: CaseDetail) => detail.case.rfq_versions.at(-1) ?? null;
export const currentPo = (detail: CaseDetail) => detail.case.po_versions.at(-1) ?? null;

/** The buyer's last comment on this draft and what the agent answered (CASE-09b). */
export function lastChange(detail: CaseDetail, target: "RFQ" | "PO"): ChangeRequest | null {
  return detail.case.change_requests.filter((c) => c.target === target).at(-1) ?? null;
}

export function incoterm(value: Incoterm | string | null | undefined): string {
  if (!value) return "—";
  if (typeof value === "string") return value;
  return [value.rule, value.named_place].filter(Boolean).join(" ");
}

export const supplierName = (detail: CaseDetail, id: string) =>
  detail.supplier_info[id]?.name ?? detail.suppliers[id] ?? id;

/** The quote that counts for a supplier: the latest one. */
export function latestQuote(detail: CaseDetail, supplierId: string): Quote | null {
  return detail.case.quotes.filter((q) => q.supplier_id === supplierId).at(-1) ?? null;
}

export type ReplyKind = "valid" | "unread" | "declined" | "waiting";

export interface ReplyRow {
  id: string;
  name: string;
  email: string;
  reply: ReplyKind;
  received: string | null;
  total: number | null;
  currency: string | null;
}

/** One row per invited supplier for the "waiting for quotes" table (CASE-12). */
export function replies(detail: CaseDetail): ReplyRow[] {
  const rfq = currentRfq(detail);
  if (!rfq) return [];
  const rows = detail.case.comparison?.rows ?? [];
  return rfq.supplier_ids.map((id) => {
    const quote = latestQuote(detail, id);
    const row = rows.find((r) => r.supplier_id === id);
    const reply: ReplyKind = !quote ? "waiting" : quote.status === "VALID" ? "valid" : quote.status === "DECLINED" ? "declined" : "unread";
    return {
      id,
      name: supplierName(detail, id),
      email: detail.supplier_info[id]?.email ?? "",
      reply,
      received: quote?.received_at ?? null,
      total: row?.total ?? null,
      currency: row?.currency ?? rfq.currency,
    };
  });
}

/** Why the case needs a check (§6.3 G), in plain sentences. */
export function checkNotes(detail: CaseDetail): string[] {
  const c = detail.case;
  const notes: string[] = [];
  if (c.state === "QUOTES_INSUFFICIENT") {
    for (const r of replies(detail)) {
      if (r.reply === "declined") notes.push(`${r.name} declined to quote.`);
      if (r.reply === "unread") notes.push(`The quote from ${r.name} could not be read. The original email is kept in the case record.`);
    }
    const silent = replies(detail).filter((r) => r.reply === "waiting").length;
    const rfq = currentRfq(detail);
    if (silent) notes.push(`${format.plural(silent, "supplier")} did not reply before the deadline${rfq ? ` (${format.day(rfq.response_deadline)})` : ""}.`);
    return notes;
  }
  const followUps = c.follow_ups.filter((f) => f.status === "NEEDS_BUYER");
  if (followUps.length) {
    notes.push("The requester wrote again after the RFQ was sent, so the change was not applied.");
    notes.push("Review it. If it stands, invite suppliers again or tell the ones already invited.");
    return notes;
  }
  notes.push(...(c.decision.reasons ?? []).map(reasonText));
  if (c.agent_note) notes.push(c.agent_note);
  const failure = detail.timeline.filter((e) => e.problem).at(-1);
  if (failure && failure.detail && !notes.includes(failure.detail)) notes.push(`${failure.text}: ${failure.detail}`);
  return notes;
}

/** The PO total split into lines and extra costs (CASE-17). */
export function poSplit(detail: CaseDetail): Array<{ label: string; amount: number | null }> {
  const po = currentPo(detail);
  if (!po) return [];
  const extra = (kind: string) => {
    const costs = po.extra_costs.filter((x) => x.kind === kind);
    return costs.length ? costs.reduce((n, x) => n + x.amount, 0) : null;
  };
  const other = extra("OTHER");
  return [
    { label: "Lines", amount: po.subtotal ?? po.lines.reduce((n, l) => n + (l.line_total ?? 0), 0) },
    { label: "Freight", amount: extra("FREIGHT") },
    { label: "Tooling", amount: extra("TOOLING") },
    ...(other != null ? [{ label: "Other", amount: other }] : []),
  ];
}

/** "Incoterm mismatch: quoted EXW Monterrey" from a QuoteIssue or a plain string. */
const APPROVAL: Record<string, string> = {
  UNKNOWN: "The request does not say who approved this purchase.",
  PENDING: "The purchase is still waiting for approval on the requester's side.",
  DRAFT: "The request is still a draft on the requester's side.",
};

/** The rules' reasons (rules/next_action.py) in the buyer's words. */
export function reasonText(reason: string): string {
  const approval = /^requisition approval is (\w+)$/.exec(reason);
  if (approval) return APPROVAL[approval[1]] ?? `Approval: ${approval[1].toLowerCase()}.`;
  const missing = /^missing: (.+)$/.exec(reason);
  if (missing) return `Missing: ${missing[1].replace(/_/g, " ")}.`;
  const gap = /^spec gap: (.+)$/.exec(reason);
  if (gap) return `Unclear: ${gap[1]}`;
  return reason;
}

export function issueText(issue: { flag: string; detail: string } | string): string {
  if (typeof issue === "string") return issue;
  const flag = issue.flag.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());
  return issue.detail ? `${flag}: ${issue.detail}` : flag;
}

export type RecordTab = "request" | "rfq" | "quotes" | "comparison" | "po" | "follow" | "timeline" | "agent" | "cost";

/** The case record opens on the section of the current stage (§6.6). */
export function defaultTab(detail: CaseDetail): RecordTab {
  const by: Record<string, RecordTab> = { request: "request", rfq: "rfq", quotes: "quotes", comparison: "comparison", po: "po", done: "timeline" };
  return by[detail.card.column] ?? "request";
}
