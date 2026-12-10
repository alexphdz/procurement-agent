import type { Board, Card } from "./api";

/** Test data shaped like /api/board. */
export function card(over: Partial<Card> = {}): Card {
  return {
    case_id: "PR-26-9302",
    title: "Corrugated boxes + 2 more",
    title_main: "Corrugated boxes",
    more_items: 2,
    requester: "Ana",
    column: "rfq",
    state: "RFQ_PENDING_APPROVAL",
    status: "RFQ ready for 4 suppliers: needs your approval",
    attention: false,
    follow_ups_to_review: 0,
    action: null,
    action_label: null,
    busy: false,
    busy_label: null,
    quotes: null,
    security_flags: 0,
    created_at: "2026-12-09T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
    deadline: null,
    figures: {},
    ...over,
  };
}

export function board(cards: Card[], over: Partial<Board> = {}): Board {
  return {
    columns: [],
    cards,
    needs_you: cards.filter((c) => c.action),
    incoming: [],
    activity: [],
    mode: "simulated",
    buyer: "Alexis",
    buyer_address: "pa-alexis@quoly.app",
    ai_cost_today: 0,
    ...over,
  };
}
