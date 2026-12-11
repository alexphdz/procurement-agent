import { board, card } from "./fixtures";
import { breakdown, changed, decisionFigures, deadlineWords, filterCases, home, rowFigure, situation } from "./cases";

const NOW = new Date(2026, 11, 10, 15);

describe("situation: exactly one per case, in priority order", () => {
  test("your turn beats everything; working, check, in progress, closed", () => {
    expect(situation(card({ action: "approve_rfq", action_label: "Approve the RFQ", attention: true }))).toEqual({ kind: "you", word: "Approve the RFQ" });
    expect(situation(card({ busy: true, busy_label: "Agent: drafting the RFQ", attention: true }))).toEqual({ kind: "work", word: "Agent: drafting the RFQ" });
    expect(situation(card({ busy: true, busy_label: "Reading request.pdf" })).word).toBe("Agent: reading request.pdf");
    expect(situation(card({ attention: true, follow_ups_to_review: 1 })).word).toBe("Check · 1 follow-up to review");
    expect(situation(card({ column: "quotes" })).kind).toBe("wait");
    expect(situation(card({ column: "done", state: "PO_SENT" }))).toEqual({ kind: "done", word: "Closed · sent" });
    expect(situation(card({ column: "done", state: "RFQ_REJECTED" }))).toEqual({ kind: "off", word: "Closed · rejected" });
    expect(situation(card({ column: "done", state: "INTAKE_DONE" })).word).toBe("Closed · cancelled");
  });
});

describe("the Cases home", () => {
  const decisions = [
    card({ case_id: "A", action: "approve_rfq", updated_at: "2026-12-10T09:00:00Z", figures: { suppliers: 4, answer_by: "2026-12-14" } }),
    card({ case_id: "B", action: "send_questions", updated_at: "2026-12-10T12:00:00Z", figures: { missing: 2, items: 1 } }),
    card({ case_id: "C", action: "approve_po", column: "po", figures: { total: 48720, currency: "MXN", warnings: 2, supplier: "Acme" } }),
  ];
  const others = [
    card({ case_id: "D", column: "quotes", quotes: { received: 2, invited: 4 }, deadline: "2026-12-13" }),
    card({ case_id: "E", column: "quotes", quotes: { received: 1, invited: 3 }, deadline: "2026-12-11" }),
    card({ case_id: "F", attention: true, column: "comparison" }),
    card({ case_id: "G", busy: true, busy_label: "Agent: drafting the RFQ", column: "request" }),
    card({ case_id: "H", column: "done", state: "PO_SENT" }),
  ];
  const view = home(board([...decisions, ...others], { incoming: [{ id: "j1", label: "Reading request.pdf", started_at: "2026-12-10T14:59:00Z" }] }));

  test("decisions newest first, with their breakdown; done cases are not open", () => {
    expect(view.decisions.map((c) => c.case_id)).toEqual(["B", "C", "A"]);
    expect(breakdown(view.decisions)).toEqual(["1 RFQ to approve", "1 PO to approve", "1 set of questions"]);
    expect(view.open).toHaveLength(7);
    expect(view.done.map((c) => c.case_id)).toEqual(["H"]);
  });

  test("to check, waiting on others, the agent's work and the suppliers still to reply", () => {
    expect(view.toCheck.map((c) => c.case_id)).toEqual(["F"]);
    expect(view.waitingOnOthers.map((c) => c.case_id).sort()).toEqual(["D", "E"]);
    expect(view.working.map((w) => w.title)).toEqual(["New · reading the request", "Agent: drafting the RFQ"]);
    expect(view.waitingSuppliers).toEqual({ suppliers: 4, cases: 2, nextDeadline: "2026-12-11" });
    expect(deadlineWords("2026-12-11", NOW)).toBe("tomorrow");
    expect(deadlineWords("2026-12-09", NOW)).toBe("passed");
  });

  test("pipeline counts open cases per stage and calls out only what needs you or a check", () => {
    const stage = (key: string) => view.pipeline.find((s) => s.key === key)!;
    expect(stage("quotes")).toMatchObject({ count: 2, needsYou: 0, toCheck: 0 });
    expect(stage("rfq")).toMatchObject({ count: 2, needsYou: 2, toCheck: 0 });
    expect(stage("comparison")).toMatchObject({ count: 1, needsYou: 0, toCheck: 1 });
    expect(stage("request")).toMatchObject({ count: 1, needsYou: 0, toCheck: 0 }); // working shows above, not here
    expect(view.pipeline.map((s) => s.key)).not.toContain("done");
  });

  test("an empty company", () => {
    expect(home(board([])).empty).toBe(true);
  });
});

describe("figures of each decision", () => {
  test("questions, RFQ, comparison and PO", () => {
    expect(decisionFigures(card({ action: "send_questions", figures: { missing: 1, items: 3 } }), NOW)).toEqual([
      { value: "1", label: "detail missing" },
      { value: "3", label: "items" },
    ]);
    expect(decisionFigures(card({ action: "approve_rfq", figures: { suppliers: 4, answer_by: "2026-12-14" } }), NOW)![1]).toEqual({ value: "14 Dec", label: "answer by" });
    expect(rowFigure(card({ action: "choose_supplier", figures: { best_total: 18350, currency: "MXN", best_supplier: "Empaques Acme" } }), NOW)).toEqual({
      value: "18,350.00 MXN",
      note: "best: Empaques Acme",
    });
    expect(rowFigure(card({ action: "approve_po", figures: { total: 48720, currency: "MXN", warnings: 2 } }), NOW)).toEqual({ value: "48,720.00 MXN", note: "2 warnings", flag: true });
  });
});

describe("all cases and changes", () => {
  test("search by item, ID or status; decisions first", () => {
    const cards = [card({ case_id: "PR-1", title: "Shipping tape", column: "quotes" }), card({ case_id: "PR-2", title: "Gloves", action: "approve_rfq" })];
    expect(filterCases(cards, "all", "").map((c) => c.case_id)).toEqual(["PR-2", "PR-1"]);
    expect(filterCases(cards, "all", "tape").map((c) => c.case_id)).toEqual(["PR-1"]);
    expect(filterCases(cards, "all", "pr-2").map((c) => c.case_id)).toEqual(["PR-2"]);
    expect(filterCases(cards, "quotes", "").map((c) => c.case_id)).toEqual(["PR-1"]);
  });

  test("a case is 'just changed' when its stage, status or situation moved", () => {
    const before = board([card({ case_id: "X" }), card({ case_id: "Y" })]);
    const after = board([card({ case_id: "X", status: "Sending the RFQ" }), card({ case_id: "Y" }), card({ case_id: "Z" })]);
    expect([...changed(before, after)]).toEqual(["X"]);
    expect(changed(null, after).size).toBe(0);
  });
});
