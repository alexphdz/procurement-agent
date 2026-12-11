import { detail, quote } from "./fixtures";
import { checkNotes, defaultTab, incoterm, issueText, poSplit, replies, view } from "./model";

describe("one 'now' block per state (§6.3)", () => {
  test("decisions, working, closed, check, waiting", () => {
    expect(view(detail())).toBe("approveRfq");
    expect(view(detail({ card: { action: "send_questions" } }))).toBe("questions");
    expect(view(detail({ card: { action: "choose_supplier" } }))).toBe("choose");
    expect(view(detail({ card: { action: "approve_po" } }))).toBe("approvePo");
    expect(view(detail({ card: { action: null, busy: true } }))).toBe("working");
    expect(view(detail({ card: { action: null, column: "done" } }))).toBe("closed");
    expect(view(detail({ card: { action: null, attention: true } }))).toBe("check");
    expect(view(detail({ card: { action: null, column: "quotes" }, case: { state: "RECEIVING_QUOTES" } }))).toBe("quotes");
    expect(view(detail({ card: { action: null }, case: { state: "QUOTES_CLOSED" } }))).toBe("working");
  });

  test("questions sent and waiting for the requester", () => {
    const q = { to: "ana@x.mx", subject: "S", body: "B", needed: [], status: "SENT" as const, approved_by: "Alexis", sent_at: "2026-12-10T10:00:00Z" };
    expect(view(detail({ card: { action: null, column: "request" }, case: { state: "INTAKE_DONE", questions: [q] } }))).toBe("questionsSent");
  });

  test("the agent working wins over a pending decision only when the card says so", () => {
    expect(view(detail({ card: { busy: true, action: null } }))).toBe("working");
  });
});

describe("replies and check notes", () => {
  const closed = (quotes: ReturnType<typeof quote>[]) =>
    detail({ card: { action: null, attention: true, column: "comparison" }, case: { state: "QUOTES_INSUFFICIENT", quotes } });

  test("one row per invited supplier with its reply", () => {
    const d = closed([quote({ supplier_id: "SUP-1", status: "DECLINED" }), quote({ supplier_id: "SUP-2", status: "EXTRACTION_FAILED" })]);
    expect(replies(d).map((r) => [r.name, r.reply])).toEqual([
      ["Cartonera del Bajío", "declined"],
      ["Empaques Acme", "unread"],
      ["Grupo Ondupack", "waiting"],
    ]);
    expect(checkNotes(d)).toEqual([
      "Cartonera del Bajío declined to quote.",
      "The quote from Empaques Acme could not be read. The original email is kept in the case record.",
      "1 supplier did not reply before the deadline (14 Dec).",
    ]);
  });

  test("the latest quote of a supplier counts", () => {
    const d = closed([quote({ supplier_id: "SUP-1", status: "EXTRACTION_FAILED" }), quote({ supplier_id: "SUP-1", status: "VALID", quote_id: "Q-2" })]);
    expect(replies(d)[0].reply).toBe("valid");
  });

  test("other checks: the agent's reasons and a follow-up that needs the buyer", () => {
    expect(checkNotes(detail({ case: { decision: { action: "HOLD_FOR_APPROVAL", reasons: ["Pending with Finance."] } } }))).toEqual(["Pending with Finance."]);
    expect(checkNotes(detail({ case: { decision: { action: "HOLD_FOR_APPROVAL", reasons: ["requisition approval is UNKNOWN"] } } }))).toEqual([
      "The request does not say who approved this purchase.",
    ]);
    const follow = { at: "2026-12-10T18:05:00Z", source: "email", kind: "CORRECTION" as const, summary: "Qty 2,000", changes: [], rejected_changes: [], status: "NEEDS_BUYER" as const, detail: "" };
    expect(checkNotes(detail({ case: { follow_ups: [follow] } }))[0]).toMatch(/wrote again after the RFQ was sent/);
  });
});

describe("small formats", () => {
  test("incoterm, issues, PO split, record tab", () => {
    expect(incoterm({ rule: "FCA", named_place: "Apodaca, N.L." })).toBe("FCA Apodaca, N.L.");
    expect(incoterm("DAP")).toBe("DAP");
    expect(incoterm(null)).toBe("—");
    expect(issueText({ flag: "INCOTERM_MISMATCH", detail: "quoted EXW" })).toBe("Incoterm mismatch: quoted EXW");
    const po = {
      po_number: "PO-1", supplier_id: "SUP-1", supplier_name: "Cartonera", supplier_email: "x@y.mx",
      lines: [{ rfq_item: 1, description: "Box", quantity: 10, unit: "piece", unit_price: 5, line_total: 50 }],
      extra_costs: [{ kind: "FREIGHT", description: "Flete", amount: 12 }],
      subtotal: 50, total: 62, currency: "MXN", incoterm: "FCA", lead_time_days: 7, payment_terms: null,
      required_by: null, delivery_site: "Planta", cost_center: null, warnings: [],
    };
    expect(poSplit(detail({ case: { po_versions: [po] } }))).toEqual([
      { label: "Lines", amount: 50 },
      { label: "Freight", amount: 12 },
      { label: "Tooling", amount: null },
    ]);
    expect(defaultTab(detail({ card: { column: "done" } }))).toBe("timeline");
  });
});
