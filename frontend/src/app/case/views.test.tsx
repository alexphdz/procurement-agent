import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { ToastProvider } from "../../design-system";
import { detail, quote } from "./fixtures";
import type { ComparisonRow, PurchaseOrder } from "./types";
import { ApprovePo, Choose, Quotes } from "./views/Commercial";
import { ApproveRfq, Questions } from "./views/Decisions";
import { Check, Closed, type ViewProps } from "./views/Status";

const NOW = new Date(2026, 11, 10, 15);
const props = (d = detail()): ViewProps => ({ detail: d, now: NOW, refresh: vi.fn(), open: vi.fn(), openRecord: vi.fn() });
const wrap = (ui: ReactNode) => render(<ToastProvider>{ui}</ToastProvider>);
const ok = () => vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 200 }));
const sent = (fetch: ReturnType<typeof ok>) => fetch.mock.calls.map(([url, init]) => [String(url), init?.body ? JSON.parse(String(init.body)) : null]);

afterEach(() => vi.restoreAllMocks());

describe("approve the RFQ (B)", () => {
  test("shows the suppliers with their addresses and the exact email as plain text", () => {
    wrap(<ApproveRfq {...props()} />);
    expect(screen.getByRole("heading", { name: "3 suppliers" })).toBeInTheDocument();
    expect(screen.getByText("Recipients")).toBeInTheDocument();
    expect(screen.getByText("Show emails")).toBeInTheDocument(); // one line, folded
    expect(screen.getByText("ventas@cartonerabajio.mx")).toBeInTheDocument();
    const mail = screen.getByRole("region", { name: "What each supplier receives" });
    expect(mail.querySelector("pre")!.textContent).toBe("Hello,\n\n<b>exact</b> RFQ");
    expect(mail.querySelector("pre b")).toBeNull();
  });

  test("approve sends; request changes needs a comment first", async () => {
    const fetch = ok();
    const p = props();
    wrap(<ApproveRfq {...p} />);
    fireEvent.click(screen.getByRole("button", { name: "Request changes" }));
    const send = screen.getByRole("button", { name: "Send to the agent" });
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/What should the agent change/), { target: { value: "Add Ondupack" } });
    await act(async () => fireEvent.click(send));
    expect(sent(fetch)).toEqual([["/api/cases/PR-26-9302/request-rfq-changes", { comment: "Add Ondupack" }]]);
    expect(p.refresh).toHaveBeenCalled();
  });

  test("reject opens its own confirmation", () => {
    const p = props();
    wrap(<ApproveRfq {...p} />);
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(p.open).toHaveBeenCalledWith("rejectRfq");
  });
});

describe("send questions (C)", () => {
  const q = { to: null, subject: "Questions about PR-26-9302", body: "1. How many?", needed: ["Quantity", "Specification"], status: "DRAFT" as const, approved_by: null, sent_at: null };

  test("with an unknown requester the email must be typed before sending", async () => {
    const fetch = ok();
    wrap(<Questions {...props(detail({ card: { action: "send_questions" }, case: { state: "INTAKE_DONE", questions: [q] } }))} />);
    expect(screen.getByRole("heading", { name: "2 details are missing" })).toBeInTheDocument();
    const approve = screen.getByRole("button", { name: "Approve and send" });
    expect(approve).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Requester email"), { target: { value: "ana@empaquesnorte.mx" } });
    await act(async () => fireEvent.click(approve));
    expect(sent(fetch)).toEqual([["/api/cases/PR-26-9302/send-questions", { to: "ana@empaquesnorte.mx" }]]);
  });
});

const row = (over: Partial<ComparisonRow>): ComparisonRow => ({
  supplier_id: "SUP-1", supplier_name: "Cartonera del Bajío", comparable: true, reasons: [], warnings: [], items_subtotal: 100,
  extra_costs: 0, total: 100, currency: "MXN", lead_time_days: 5, on_time: true, score: 0.9, rank: 1, history: [], ...over,
});
const comparison = (rows: ComparisonRow[]) => ({ status: "FINAL" as const, currency: "MXN", weights: { price: 0.7, lead_time: 0.3 }, rows, summary: "Cartonera is best.", history: [] });

describe("choose a supplier (E)", () => {
  test("choosing anyone but #1 needs a reason", async () => {
    const fetch = ok();
    const rows = [row({}), row({ supplier_id: "SUP-2", supplier_name: "Empaques Acme", total: 120, rank: 2, score: 0.8, warnings: [{ flag: "LATE", detail: "2 days late" }] })];
    wrap(<Choose {...props(detail({ card: { action: "choose_supplier" }, case: { state: "COMPARISON_READY", comparison: comparison(rows), quotes: [quote(), quote({ supplier_id: "SUP-2" })] } }))} />);
    expect(screen.getByRole("heading", { name: "Cartonera del Bajío" })).toBeInTheDocument();
    expect(screen.getByText(/Best of 2 replies, 2 comparable/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Other quotes" })).toBeInTheDocument();
    expect(screen.getByText("Late: 2 days late")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Choose Empaques Acme"));
    expect(screen.getByText("Rank 1 · recommended · not selected")).toBeInTheDocument();
    const choose = screen.getByRole("button", { name: "Choose Empaques Acme and draft the PO" });
    expect(choose).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Why Empaques Acme instead of #1/), { target: { value: "Faster" } });
    await act(async () => fireEvent.click(choose));
    expect(sent(fetch)).toEqual([["/api/cases/PR-26-9302/choose", { supplier_id: "SUP-2", reason: "Faster" }]]);
  });

  test("one comparable quote warns that the minimum was not reached; non-comparable rows say why", () => {
    const rows = [row({}), row({ supplier_id: "SUP-2", supplier_name: "Grupo Ondupack", comparable: false, rank: null, reasons: [{ flag: "CURRENCY_MISMATCH", detail: "quoted USD" }] })];
    wrap(<Choose {...props(detail({ card: { action: "choose_supplier" }, case: { state: "COMPARISON_READY", comparison: comparison(rows) } }))} />);
    expect(screen.getByText("Minimum not reached")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Other quotes" })).toBeNull();
    expect(screen.getByText("1 reply, no rank and no choice")).toBeInTheDocument();
    expect(screen.getByText("Currency mismatch: quoted USD")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose Cartonera del Bajío and draft the PO" })).toBeEnabled();
  });
});

const po: PurchaseOrder = {
  po_number: "PO-0094", supplier_id: "SUP-1", supplier_name: "Cartonera del Bajío", supplier_email: "ventas@cartonerabajio.mx",
  lines: [{ rfq_item: 1, description: "Kraft paper roll", quantity: 40, unit: "roll", unit_price: 980, line_total: 39200 }],
  extra_costs: [{ kind: "FREIGHT", description: "Freight", amount: 1200 }], subtotal: 39200, total: 40400, currency: "MXN",
  incoterm: "FCA", lead_time_days: 7, payment_terms: "30 days net", required_by: "2026-12-15", delivery_site: "Planta Apodaca",
  cost_center: "CC-410", warnings: ["The 7-day lead time leaves 1 day before the required date."],
};

describe("approve the PO (F)", () => {
  test("total, warnings above the button, exact email, and approve", async () => {
    const fetch = ok();
    wrap(
      <ApprovePo
        {...props(detail({ card: { action: "approve_po" }, case: { state: "PO_PENDING_APPROVAL", po_versions: [po] }, outgoing: { rfq: null, po: { to: "ventas@cartonerabajio.mx", subject: "Purchase Order PO-0094", body: "Hello Rocío" } } }))}
      />,
    );
    expect(screen.getByRole("heading", { name: "Cartonera del Bajío" })).toBeInTheDocument();
    expect(screen.getByText("40,400.00 MXN")).toBeInTheDocument();
    expect(screen.getByText("1 thing to know before you approve")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "What the supplier receives" })).toHaveTextContent("Purchase Order PO-0094");
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Approve and send the PO" })));
    expect(sent(fetch)).toEqual([["/api/cases/PR-26-9302/approve-po", {}]]);
  });
});

describe("waiting for quotes (H) and checks (G)", () => {
  test("nothing to compare yet: close reception is off", () => {
    const p = props(detail({ card: { action: null, column: "quotes" }, case: { state: "RECEIVING_QUOTES" }, can_add_quote: true, can_invite: true, can_close_reception: true }));
    wrap(<Quotes {...p} />);
    expect(screen.getByRole("heading", { name: "No replies yet" })).toBeInTheDocument();
    expect(screen.getAllByText("Waiting")).toHaveLength(3);
    expect(screen.getByRole("button", { name: "Close reception now" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Add a quote" }));
    expect(p.open).toHaveBeenCalledWith("addQuote");
  });

  test("closed without valid quotes explains why and offers what to do", () => {
    const d = detail({
      card: { action: null, attention: true, column: "comparison", status: "Reception closed without valid quotes: review the case" },
      case: { state: "QUOTES_INSUFFICIENT", quotes: [quote({ status: "DECLINED" })] },
      can_correct: false, can_invite: true, can_add_quote: true,
    });
    wrap(<Check {...props(d)} />);
    expect(screen.getByText("Cartonera del Bajío declined to quote.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Invite more suppliers" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Correct the request" })).toBeNull();
  });

  test("a sent PO says who approved it and when", () => {
    const d = detail({
      card: { action: null, column: "done", state: "PO_SENT" },
      case: { state: "PO_SENT", po_versions: [po], po_approval: { decision: "APPROVED", decided_by: "Alexis", decided_at: "2026-12-10T21:04:00", comment: null } },
    });
    wrap(<Closed {...props(d)} />);
    expect(screen.getByRole("heading", { name: "PO sent to Cartonera del Bajío" })).toBeInTheDocument();
    expect(screen.getByText(/PO-0094 for 40,400.00 MXN · approved by Alexis · 10 Dec · 21:04/)).toBeInTheDocument();
    expect(screen.getByText("This case is closed. Nothing else can be decided here.")).toBeInTheDocument();
  });
});

describe("correct the request (CASEX-11)", () => {
  test("writing who approved it marks the requisition approved", async () => {
    const { CaseDialog } = await import("./dialogs");
    const sent: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
      if (init?.body) sent.push(JSON.parse(String(init.body)));
      return new Response("{}", { status: 200 });
    });
    const held = detail({ case: { state: "INTAKE_DONE", decision: { action: "HOLD_FOR_APPROVAL", reasons: [] } } });
    await act(async () => {
      render(
        <ToastProvider>
          <CaseDialog dialog="correct" detail={held} onClose={() => undefined} refresh={() => undefined} />
        </ToastProvider>,
      );
    });
    fireEvent.change(screen.getByLabelText(/Approved by, and how/), { target: { value: "Laura Méndez, by email" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Apply the correction" })));
    expect(sent[0]).toMatchObject({ requisition_approval: "APPROVED", approval_note: "Laura Méndez, by email" });
    vi.restoreAllMocks();
  });
});
