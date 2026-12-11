import { act, fireEvent, render, screen } from "@testing-library/react";
import { ToastProvider } from "../../design-system";
import { Assistant, type ChatMessage } from "./Assistant";

const at = "2026-12-10T20:46:00Z";
const msg = (over: Partial<ChatMessage>): ChatMessage => ({ id: Math.random().toString(36), at, role: "agent", text: "", focus: null, proposal: null, ...over });

/** The chat API: GET returns the conversation; POSTs are recorded and answered. */
function serve(messages: ChatMessage[], answers: Record<string, () => Response> = {}, thinking = false) {
  const posts: Array<{ url: string; body: unknown }> = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "POST") {
      posts.push({ url, body: init.body ? JSON.parse(String(init.body)) : null });
      const answer = Object.keys(answers).find((k) => url.startsWith(k));
      return answer ? answers[answer]() : new Response("{}", { status: 200 });
    }
    return new Response(JSON.stringify({ messages, thinking }), { status: 200 });
  });
  return posts;
}

const open = async (caseId: string | null = "PR-26-9291") => {
  await act(async () => {
    render(
      <ToastProvider>
        <Assistant caseId={caseId} onClose={() => undefined} />
      </ToastProvider>,
    );
  });
};

afterEach(() => vi.restoreAllMocks());

describe("assistant (CHAT-01…14)", () => {
  test("empty: example questions are sent with the case in focus; the focus can widen to all cases", async () => {
    const posts = serve([]);
    await open();
    expect(screen.getByText(/About/)).toHaveTextContent("About PR-26-9291");
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "What needs me today?" })));
    expect(posts[0]).toEqual({ url: "/api/chat", body: { text: "What needs me today?", focus: "PR-26-9291" } });
    expect(String(vi.mocked(fetch).mock.calls[0][0])).toBe("/api/chat?focus=PR-26-9291");
    fireEvent.click(screen.getByRole("button", { name: "Ask about all cases" }));
    expect(screen.getByText("About all cases")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to PR-26-9291" })).toBeInTheDocument();
  });

  test("messages: the buyer, the agent (bold only), an error, thinking, and a refusal while answering", async () => {
    serve(
      [
        msg({ role: "buyer", text: "Which suppliers have not replied yet?", focus: "PR-26-9291" }),
        msg({ text: "Reception **closes in 3 days**. <i>not html</i>" }),
        msg({ role: "system", text: "✗ The agent could not answer: timeout" }),
      ],
      { "/api/chat": () => new Response(JSON.stringify({ detail: "The agent is still answering your previous message" }), { status: 409 }) },
      true,
    );
    await open();
    expect(screen.getAllByText(/^\d\d:\d\d$/).length).toBe(1);
    expect(screen.getByText("closes in 3 days").tagName).toBe("B");
    expect(screen.getByText(/<i>not html<\/i>/)).toBeInTheDocument();
    expect(screen.getByText("The agent could not answer: timeout")).toBeInTheDocument();
    expect(screen.getByText("The agent is thinking…")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ask about this case"), { target: { value: "also the RFQ" } });
    await act(async () => fireEvent.submit(screen.getByLabelText("Ask about this case").closest("form")!));
    expect(screen.getByText("The agent is still answering your previous message")).toBeInTheDocument();
  });

  test("choosing someone other than #1 in a decision card needs a reason, then confirms with it", async () => {
    const proposal = {
      id: "p1", case_id: "PR-26-9288", action: "choose_supplier", kind: "decision" as const, summary: "Choose", status: "PENDING" as const, result: "",
      facts: {
        rows: [
          { supplier_id: "S1", supplier: "Empaques Acme", rank: 1, total: 18350, currency: "MXN", lead_time_days: 6, notes: [] },
          { supplier_id: "S2", supplier: "Plásticos Monterrey", rank: 2, total: 17940, currency: "MXN", lead_time_days: 12, notes: [{ flag: "LATE" }] },
        ],
      },
    };
    const posts = serve([msg({ proposal })]);
    await open();
    expect(screen.getByText("Your turn")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/2 · Plásticos Monterrey/));
    const go = screen.getByRole("button", { name: "Choose and draft the PO" });
    expect(go).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Why not #1/), { target: { value: "Faster delivery confirmed" } });
    await act(async () => fireEvent.click(go));
    expect(posts.at(-1)).toEqual({ url: "/api/chat/proposals/p1/confirm", body: { supplier_id: "S2", reason: "Faster delivery confirmed" } });
  });

  test("the buyer can start a new conversation about the case", async () => {
    const posts = serve([msg({ role: "buyer", text: "hola", focus: "PR-26-9291" })]);
    await open();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "New conversation" })));
    expect(posts[0]).toEqual({ url: "/api/chat/new", body: { focus: "PR-26-9291" } });
  });

  test("an expired card cannot be confirmed; a done action shows its result", async () => {
    serve([
      msg({ proposal: { id: "p2", case_id: "PR-1", action: "approve_po", kind: "decision", summary: "PO", status: "EXPIRED", result: "", facts: {} } }),
      msg({ proposal: { id: "p3", case_id: "PR-1", action: "invite_suppliers", kind: "action", summary: "Invite 2 suppliers", status: "DONE", result: "RFQ sent to 2 more suppliers", facts: {} } }),
    ]);
    await open(null);
    expect(screen.getByText(/Expired — the draft changed/)).toBeInTheDocument();
    expect(screen.getByText("RFQ sent to 2 more suppliers")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve and send/ })).toBeNull();
  });
});
