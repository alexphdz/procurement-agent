import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { ToastProvider } from "../design-system";
import { board, card } from "./fixtures";
import { Activity, problemCount } from "./screens/Activity";
import { AllCases } from "./screens/AllCases";
import { Home } from "./screens/Home";
import { requestProblem } from "./screens/NewRequest";
import { SignIn } from "./screens/SignIn";

const NOW = new Date(2026, 11, 10, 15);
const wrap = (ui: ReactNode) => render(<ToastProvider>{ui}</ToastProvider>);

afterEach(() => vi.restoreAllMocks());

describe("sign-in (AUTH-01…06)", () => {
  test("a bad email is refused before sending, with how to fix it", () => {
    const fetch = vi.spyOn(globalThis, "fetch");
    wrap(<SignIn expired={false} ended={false} />);
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "alexis@empaques" } });
    fireEvent.click(screen.getByRole("button", { name: "Send me a link" }));
    expect(screen.getByText("Enter a valid email address, like name@company.com.")).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });

  test("the answer is the same neutral sentence; the address is sent", async () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ status: "If this address has access, we sent you a sign-in link." }), { status: 200 }),
    );
    wrap(<SignIn expired={false} ended={false} />);
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "alexis@empaques.mx" } });
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Send me a link" })));
    expect(screen.getByRole("status")).toHaveTextContent("If this address has access, we sent you a sign-in link. Check your inbox; the link works once and expires in 15 minutes.");
    expect(JSON.parse(fetch.mock.calls[0][1]!.body as string)).toEqual({ email: "alexis@empaques.mx" });
    fireEvent.click(screen.getByRole("button", { name: "Use another email" }));
    expect(screen.getByLabelText("Work email")).toHaveValue("");
  });

  test("an expired link and an ended session say so", () => {
    const { rerender } = wrap(<SignIn expired ended={false} />);
    expect(screen.getByText("That link expired or was already used. Ask for a new one.")).toBeInTheDocument();
    rerender(<ToastProvider><SignIn expired={false} ended /></ToastProvider>);
    expect(screen.getByText("Your session ended. Sign in again to continue.")).toBeInTheDocument();
  });
});

describe("Cases home (HOME-01…04)", () => {
  const decisions = [
    card({ case_id: "PR-26-9310", title_main: "Thermal labels", more_items: 0, action: "send_questions", action_label: "Send questions to the requester", updated_at: "2026-12-10T14:00:00Z", figures: { missing: 2, items: 1 } }),
    card({ case_id: "PR-26-9302", action: "approve_rfq", action_label: "Approve the RFQ", updated_at: "2026-12-10T12:00:00Z", figures: { suppliers: 4, answer_by: "2026-12-14" } }),
  ];
  const others = [
    card({ case_id: "PR-26-9291", column: "quotes", status: "Waiting for suppliers: 2 of 4 replied · closes in 3 days", quotes: { received: 2, invited: 4 }, deadline: "2026-12-13" }),
    card({ case_id: "PR-26-9270", column: "comparison", attention: true, status: "Reception closed without valid quotes: review the case" }),
  ];

  test("leads with the decisions waiting, the newest as a card, then the rest", () => {
    wrap(<Home board={board([...decisions, ...others])} onNewRequest={() => undefined} now={NOW} />);
    const needs = screen.getByRole("region", { name: "Needs you" });
    expect(within(needs).getByText("2")).toBeInTheDocument();
    expect(needs).toHaveTextContent("of 4 open cases.QUOMP is handling the other 2.");
    expect(needs).toHaveTextContent("1 RFQ to approve");
    const next = screen.getByRole("region", { name: "Next up" });
    expect(next).toHaveTextContent("Newest · Send questions to the requester");
    expect(next).toHaveTextContent("2details missing");
    expect(within(next).getByRole("link", { name: /Review questions/ })).toHaveAttribute("href", "#/cases/PR-26-9310");
    expect(screen.getByRole("region", { name: "More decisions" })).toHaveTextContent("4 suppliersanswer by 14 Dec");
    expect(screen.getByRole("region", { name: "To check" })).toHaveTextContent("Reception closed without valid quotes");
    expect(screen.getByRole("region", { name: "QUOMP is working" })).toHaveTextContent("Waiting on 2 suppliers in 1 case · next deadline in 3 days");
    const pipeline = screen.getByRole("region", { name: "Pipeline" });
    expect(pipeline).toHaveTextContent("Pipeline · 4 open");
    expect(within(pipeline).getByRole("link", { name: "RFQ: 2" })).toHaveTextContent("2 needs you");
    expect(within(pipeline).getByRole("link", { name: "Comparison: 1" })).toHaveTextContent("1 to check");
    expect(within(pipeline).getByRole("link", { name: "Quotes: 1" }).querySelector(".qx-pnote")!.textContent).toBe("");
  });

  test("nothing waiting: says so and lists what waits on others", () => {
    wrap(<Home board={board(others)} onNewRequest={() => undefined} now={NOW} />);
    expect(screen.getByText(/Nothing waiting for you\./)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Waiting on others" })).toHaveTextContent("Waiting for suppliers: 2 of 4 replied");
  });

  test("first use explains how to start", () => {
    const start = vi.fn();
    wrap(<Home board={board([])} onNewRequest={start} now={NOW} />);
    expect(screen.getByText("pa-alexis@quoly.app")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "New request" }));
    expect(start).toHaveBeenCalled();
  });

  test("a request being read shows as new work", () => {
    wrap(<Home board={board(others, { incoming: [{ id: "j", label: "Reading request.pdf", started_at: "2026-12-10T14:59:30Z" }] })} onNewRequest={() => undefined} now={NOW} />);
    expect(screen.getByRole("region", { name: "QUOMP is working" })).toHaveTextContent("New · reading the requestReading request.pdf");
  });
});

describe("all cases (HOME-05, CARD-*)", () => {
  test("stage tabs with counts, search, and the row's flags", () => {
    const cards = [
      card({ case_id: "PR-1", title_main: "Shipping tape", column: "quotes", quotes: { received: 2, invited: 4 }, deadline: "2026-12-13", security_flags: 1 }),
      card({ case_id: "PR-2", title_main: "Gloves", action: "approve_rfq", action_label: "Approve the RFQ" }),
    ];
    wrap(<AllCases board={board(cards)} stage="all" justChanged={new Set(["PR-1"])} now={NOW} />);
    expect(screen.getByRole("tab", { name: "All 2" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Quotes 1" })).toBeInTheDocument();
    const rows = screen.getAllByRole("link");
    expect(rows[0]).toHaveTextContent("Approve the RFQ"); // decisions first
    expect(rows[1]).toHaveTextContent("2 of 4");
    expect(rows[1]).toHaveTextContent("Suspicious content in the request");
    expect(rows[1]).toHaveTextContent("Just changed");
    fireEvent.change(screen.getByLabelText("Search cases"), { target: { value: "glov" } });
    expect(screen.getAllByRole("link")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Search cases"), { target: { value: "zzz" } });
    expect(screen.getByText("No case matches “zzz”.")).toBeInTheDocument();
  });
});

describe("activity (HOME-06)", () => {
  const events = [
    { at: "2026-12-10T14:59:00Z", case_id: "PR-1", actor: "agent", text: "RFQ drafted", detail: "", problem: false, who: "agent" as const, decision: false },
    { at: "2026-12-10T13:00:00Z", case_id: "PR-2", actor: "system", text: "Email blocked", detail: "Not in the directory", problem: true, who: "agent" as const, decision: false },
    { at: "2026-12-10T12:00:00Z", case_id: "PR-3", actor: "Mariana López", text: "PO approved", detail: "", problem: false, who: "member" as const, decision: true },
  ];

  test("problems are counted and the tabs filter", () => {
    const b = board([], { activity: events });
    expect(problemCount(b, new Date("2026-12-10T15:00:00Z"))).toBe(1);
    wrap(<Activity board={b} company="Grupo Empaques Norte" onClose={() => undefined} now={new Date("2026-12-10T15:00:00Z")} />);
    expect(screen.getByText("Last 3 events in Grupo Empaques Norte")).toBeInTheDocument();
    expect(screen.getByText(/Mariana López · 3 h ago/)).toHaveTextContent("PR-3 · Mariana López · 3 h ago");
    fireEvent.click(screen.getByRole("tab", { name: "Problems 1" }));
    expect(screen.queryByText("RFQ drafted")).toBeNull();
    expect(screen.getByText("Email blocked")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Decisions 1" }));
    expect(screen.getByText("PO approved")).toBeInTheDocument();
  });
});

describe("new request (NEW-04)", () => {
  test("only one accepted file or some text", () => {
    expect(requestProblem(null, "  ")).toBe("Add a file or paste the request.");
    expect(requestProblem(new File(["x"], "fotos.zip"), "")).toBe("“fotos.zip” is not accepted: use TXT, EML, PDF, Excel or JSON.");
    expect(requestProblem(new File(["x"], "pedido.PDF"), "")).toBeNull();
    expect(requestProblem(null, "Need 40 boxes")).toBeNull();
  });
});
