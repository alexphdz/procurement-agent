// What the buyer sees about a case, derived from the board (spec §3.3, §8). Pure functions.
import { format, type SituationKind, type TickKind } from "../design-system";
import type { Action, Board, Card, Column } from "./api";

/** The case screen is UI-03: until then cases open in the current app. */
export const caseHref = (id: string) => `/app#/cases/${encodeURIComponent(id)}`;

const CLOSED_OK = new Set(["PO_SENT"]);

/** Exactly one situation per case, in priority order: your turn, check, working, in progress, closed. */
export function situation(card: Card): { kind: SituationKind; word: string } {
  if (card.action) return { kind: "you", word: card.action_label ?? "Your turn" };
  if (card.busy) return { kind: "work", word: agentWords(card.busy_label) };
  if (card.attention) {
    const n = card.follow_ups_to_review;
    return { kind: "check", word: n ? `Check · ${n} follow-up${n === 1 ? "" : "s"} to review` : "Check" };
  }
  if (card.column === "done") {
    if (CLOSED_OK.has(card.state)) return { kind: "done", word: "Closed · sent" };
    return { kind: "off", word: card.state === "INTAKE_DONE" ? "Closed · cancelled" : "Closed · rejected" };
  }
  return { kind: "wait", word: "In progress" };
}

/** "Agent: drafting the RFQ" — the job labels already start with "Agent:" or say what is read. */
function agentWords(label: string | null): string {
  if (!label) return "Agent: working";
  return /^agent:/i.test(label) ? label : `Agent: ${label.charAt(0).toLowerCase()}${label.slice(1)}`;
}

/** One pipeline tick per case. */
export function tick(card: Card): TickKind {
  if (card.action) return "you";
  if (card.attention) return "chk";
  if (card.busy) return "work";
  return "on";
}

const ACTION_COUNT: Record<Action, [string, string]> = {
  approve_rfq: ["RFQ to approve", "RFQs to approve"],
  choose_supplier: ["supplier to choose", "suppliers to choose"],
  approve_po: ["PO to approve", "POs to approve"],
  send_questions: ["set of questions", "sets of questions"],
};
const ACTION_ORDER: Action[] = ["approve_rfq", "choose_supplier", "approve_po", "send_questions"];

/** "1 RFQ to approve", "2 POs to approve"… in a fixed order, only the ones present. */
export function breakdown(decisions: Card[]): string[] {
  return ACTION_ORDER.flatMap((action) => {
    const n = decisions.filter((c) => c.action === action).length;
    if (!n) return [];
    const [one, many] = ACTION_COUNT[action];
    return [`${n} ${n === 1 ? one : many}`];
  });
}

const BUTTON: Record<Action, string> = {
  approve_rfq: "Review RFQ",
  choose_supplier: "Compare quotes",
  approve_po: "Review PO",
  send_questions: "Review questions",
};
export const decisionButton = (action: Action) => BUTTON[action];

export interface Fig {
  value: string;
  label: string;
  /** A warning about the figure (rendered as a Flag). */
  flag?: boolean;
}

/** The two figures of a decision (Next up card, Then rows). */
export function decisionFigures(card: Card, now: Date = new Date()): [Fig, Fig] | null {
  const f = card.figures;
  switch (card.action) {
    case "send_questions":
      return [
        { value: format.count(f.missing ?? 0), label: (f.missing ?? 0) === 1 ? "detail missing" : "details missing" },
        { value: format.count(f.items ?? 0), label: (f.items ?? 0) === 1 ? "item" : "items" },
      ];
    case "approve_rfq":
      return [
        { value: format.count(f.suppliers ?? 0), label: (f.suppliers ?? 0) === 1 ? "supplier" : "suppliers" },
        { value: format.day(f.answer_by, now), label: "answer by" },
      ];
    case "choose_supplier":
      return [
        { value: format.money(f.best_total, f.currency), label: "best total" },
        { value: f.best_supplier ?? "—", label: "best offer" },
      ];
    case "approve_po":
      return [
        { value: format.money(f.total, f.currency), label: f.supplier ? `to ${f.supplier}` : "total" },
        f.warnings
          ? { value: format.plural(f.warnings, "warning"), label: "to read before approving", flag: true }
          : { value: "No warnings", label: "checked by the agent" },
      ];
    default:
      return null;
  }
}

/** Right side of a "Then" row: the lead figure and the line under it. */
export function rowFigure(card: Card, now: Date = new Date()): { value: string; note: string; flag?: boolean } | null {
  const f = card.figures;
  switch (card.action) {
    case "approve_rfq":
      return { value: format.plural(f.suppliers ?? 0, "supplier"), note: `answer by ${format.day(f.answer_by, now)}` };
    case "choose_supplier":
      return { value: format.money(f.best_total, f.currency), note: f.best_supplier ? `best: ${f.best_supplier}` : "best offer" };
    case "approve_po":
      return f.warnings
        ? { value: format.money(f.total, f.currency), note: format.plural(f.warnings, "warning"), flag: true }
        : { value: format.money(f.total, f.currency), note: f.supplier ?? "" };
    case "send_questions":
      return { value: `${f.missing ?? 0} missing`, note: format.plural(f.items ?? 0, "item") };
    default:
      return null;
  }
}

const newestFirst = (a: Card, b: Card) => b.updated_at.localeCompare(a.updated_at);

export const STAGES: Array<{ key: Column; label: string }> = [
  { key: "request", label: "Request" },
  { key: "rfq", label: "RFQ" },
  { key: "quotes", label: "Quotes" },
  { key: "comparison", label: "Comparison" },
  { key: "po", label: "Purchase order" },
  { key: "done", label: "Done" },
];

export interface Home {
  open: Card[];
  done: Card[];
  decisions: Card[];
  toCheck: Card[];
  waitingOnOthers: Card[];
  working: Array<{ key: string; title: string; detail: string; caseId?: string; since: string }>;
  pipeline: Array<{ key: Column; label: string; count: number; ticks: TickKind[] }>;
  waitingSuppliers: { suppliers: number; cases: number; nextDeadline: string | null };
  empty: boolean;
}

/** The Cases home, from the board. */
export function home(board: Board): Home {
  const open = board.cards.filter((c) => c.column !== "done");
  const done = board.cards.filter((c) => c.column === "done");
  const decisions = open.filter((c) => c.action).sort(newestFirst);
  const toCheck = open.filter((c) => !c.action && !c.busy && c.attention).sort(newestFirst);
  const waitingOnOthers = open.filter((c) => !c.action && !c.busy && !c.attention).sort(newestFirst);
  const working = [
    ...board.incoming.map((job) => ({ key: job.id, title: "New · reading the request", detail: job.label, since: job.started_at })),
    ...open
      .filter((c) => c.busy)
      .map((c) => ({ key: c.case_id, title: c.busy_label ?? "Working", detail: c.title_main, caseId: c.case_id, since: c.updated_at })),
  ];
  const receiving = open.filter((c) => c.column === "quotes" && c.quotes);
  const deadlines = receiving.map((c) => c.deadline).filter((d): d is string => !!d).sort();
  return {
    open,
    done,
    decisions,
    toCheck,
    waitingOnOthers,
    working,
    pipeline: STAGES.filter((s) => s.key !== "done").map((stage) => {
      const cards = open.filter((c) => c.column === stage.key);
      return { ...stage, count: cards.length, ticks: cards.map(tick) };
    }),
    waitingSuppliers: {
      suppliers: receiving.reduce((n, c) => n + Math.max(0, (c.quotes?.invited ?? 0) - (c.quotes?.received ?? 0)), 0),
      cases: receiving.length,
      nextDeadline: deadlines[0] ?? null,
    },
    empty: board.cards.length === 0 && board.incoming.length === 0,
  };
}

/** "tomorrow", "in 3 days", "today", "passed" for "next deadline …". */
export function deadlineWords(date: string, today: Date = new Date()): string {
  const text = format.deadline(date, today);
  if (text === "deadline passed") return "passed";
  return text.replace(/^closes /, "");
}

/** Cases whose stage, status or situation changed between two boards ("Just changed"). */
export function changed(before: Board | null, after: Board): Set<string> {
  if (!before) return new Set();
  const sig = (c: Card) => `${c.column}|${c.status}|${c.action}|${c.busy}|${c.attention}`;
  const old = new Map(before.cards.map((c) => [c.case_id, sig(c)]));
  return new Set(after.cards.filter((c) => old.has(c.case_id) && old.get(c.case_id) !== sig(c)).map((c) => c.case_id));
}

/** All-cases list: filter by stage and by a search over item, ID and status. */
export function filterCases(cards: Card[], stage: Column | "all", query: string): Card[] {
  const q = query.trim().toLowerCase();
  return cards
    .filter((c) => stage === "all" || c.column === stage)
    .filter((c) => !q || `${c.title_main} ${c.title} ${c.case_id} ${c.status} ${c.requester}`.toLowerCase().includes(q))
    .sort((a, b) => priority(a) - priority(b) || newestFirst(a, b));
}

function priority(card: Card): number {
  const order: SituationKind[] = ["you", "check", "work", "wait", "done", "off", "bad"];
  return order.indexOf(situation(card).kind);
}
