import { act, fireEvent, render, screen } from "@testing-library/react";
import {
  AGENT_PATTERNS, AgentField, Button, MailPreview, Modal, Notes, ProgressSteps, ProposalCard, Rail, Situation,
  Tabs, TextInput, ToastProvider, TopBar, stepClass, stepSummary, useToast, type Step, type StepStatus,
} from ".";

const LABELS = ["Request read", "RFQ drafted", "Your approval", "RFQ sent", "Quotes", "Comparison", "Your choice", "PO drafted", "Your approval", "PO sent"];
const steps = (current: number, status: StepStatus): Step[] =>
  LABELS.map((label, i) => ({ label, status: i < current ? "done" : i === current ? status : "pending" }));
const classes = (container: HTMLElement) => [...container.querySelectorAll(".qx-steps i")].map((i) => i.className);

describe("ProgressSteps maps the API's step statuses to the design system's segments", () => {
  test("buyer steps (3, 7, 9) are hollow when pending, notched when done, terracotta when current", () => {
    const { container } = render(<ProgressSteps steps={steps(6, "current")} />);
    expect(classes(container)).toEqual(["on", "on", "b on", "on", "on", "on", "b now", "", "b", ""]);
  });

  test("an agent step waiting on others is outlined; the agent working is hatched", () => {
    expect(stepClass("current", false)).toBe("cur");
    expect(stepClass("working", false)).toBe("work");
    const { container } = render(<ProgressSteps steps={steps(1, "working")} />);
    expect(classes(container).slice(0, 3)).toEqual(["on", "work", "b"]);
  });

  test("a stopped flow is crimson, also on a buyer step (RFQ rejected)", () => {
    const { container } = render(<ProgressSteps steps={steps(2, "stopped")} />);
    expect(classes(container)[2]).toBe("b stop");
  });

  test("it announces the step in words", () => {
    render(<ProgressSteps steps={steps(2, "current")} />);
    expect(screen.getByRole("img")).toHaveAccessibleName("Step 3 of 10 · Your approval");
    expect(stepSummary(LABELS.map((label) => ({ label, status: "done" as const })))).toEqual({ number: 10, total: 10, label: "PO sent" });
  });
});

describe("AgentField", () => {
  test("every state is the design system's 32-dot pattern", () => {
    for (const pattern of Object.values(AGENT_PATTERNS)) expect(pattern).toHaveLength(32);
    expect([...AGENT_PATTERNS.you].filter((d) => d === "y")).toHaveLength(1); // one square waits on you
    expect([...AGENT_PATTERNS.fail].filter((d) => d === "x")).toHaveLength(1); // one failure diamond
  });

  test("it is decorative and moves only while working or waiting", () => {
    const { container, rerender } = render(<AgentField state="work" />);
    const field = container.querySelector(".qx-field")!;
    expect(field).toHaveAttribute("aria-hidden", "true");
    expect(field).toHaveClass("qx-field--work");
    expect(field.querySelectorAll("i")).toHaveLength(32);
    rerender(<AgentField state="done" />);
    expect(container.querySelector(".qx-field")).not.toHaveClass("qx-field--work");
    expect(container.querySelectorAll(".qx-field i.s")).toHaveLength(32);
  });
});

describe("status", () => {
  test("a situation always has its word; working adds the sweeping strip", () => {
    const { container } = render(<Situation kind="work">Agent: reading the quote</Situation>);
    expect(container.querySelector(".qx-sit--work .qx-strip")).not.toBeNull();
    expect(screen.getByText("Agent: reading the quote")).toBeInTheDocument();
  });

  test("notes count themselves and render nothing when empty", () => {
    const { container, rerender } = render(<Notes notes={[]} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<Notes notes={[{ title: "Tight date.", text: "1 day of margin." }, { text: "Valid until 12 Dec." }]} />);
    expect(screen.getByText("2 things to know before you approve")).toBeInTheDocument();
  });
});

describe("untrusted text is plain text", () => {
  test("markup in an outgoing message is shown as characters, never rendered", () => {
    const body = '<b>bold</b> <a href="https://evil.example">link</a>';
    const { container } = render(<MailPreview title="What the supplier receives" to="a@b.mx" subject="PO" body={body} />);
    expect(container.querySelector("pre")!.textContent).toBe(body);
    expect(container.querySelector("pre b, pre a")).toBeNull();
  });
});

describe("actions and forms are accessible", () => {
  test("a busy button is disabled and announced as busy", () => {
    render(<Button variant="go" busy>Approve and send</Button>);
    const button = screen.getByRole("button", { name: "Approve and send" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(button).toHaveClass("qx-btn", "qx-btn--go");
  });

  test("tabs mark the selected one", () => {
    const change = vi.fn();
    render(<Tabs label="Filter" value="all" onChange={change} items={[{ key: "all", label: "All", count: 3 }, { key: "quotes", label: "Quotes" }]} />);
    expect(screen.getByRole("tab", { name: "All 3" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Quotes" }));
    expect(change).toHaveBeenCalledWith("quotes");
  });

  test("an error replaces the hint, marks the field invalid and describes it", () => {
    render(<TextInput label="Email" hint="Work email" error="Enter a valid email address." />);
    const input = screen.getByLabelText("Email");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Enter a valid email address.");
    expect(screen.queryByText("Work email")).toBeNull();
  });
});

describe("overlays", () => {
  test("a modal closes on Escape and takes the focus", () => {
    const close = vi.fn();
    render(
      <Modal title="Close reception now?" onClose={close} footer={<Button>Compare</Button>}>
        text
      </Modal>,
    );
    expect(screen.getByRole("dialog", { name: "Close reception now?" })).toContainElement(document.activeElement as HTMLElement);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(close).toHaveBeenCalled();
  });

  test("toasts disappear by themselves, late outcomes stay until dismissed", () => {
    vi.useFakeTimers();
    function Trigger() {
      const toast = useToast();
      return (
        <>
          <button onClick={() => toast.show("RFQ approved")}>quick</button>
          <button onClick={() => toast.show("New case created", { sticky: true })}>late</button>
        </>
      );
    }
    render(<ToastProvider><Trigger /></ToastProvider>);
    fireEvent.click(screen.getByText("quick"));
    fireEvent.click(screen.getByText("late"));
    act(() => vi.advanceTimersByTime(10000));
    expect(screen.queryByText("RFQ approved")).toBeNull();
    expect(screen.getByText("New case created")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("New case created")).toBeNull();
    vi.useRealTimers();
  });
});

describe("shell", () => {
  const member = { name: "Alexis Rivera", email: "alexis@empaquesnorte.mx", role: "admin" as const, company: "Grupo Empaques Norte" };
  const rail = (props: Partial<Parameters<typeof Rail>[0]> = {}) => (
    <Rail
      section="cases"
      needsYou={0}
      hrefs={{ cases: "#/", suppliers: "#/suppliers", history: "#/history" }}
      onNewRequest={() => undefined}
      onAssistant={() => undefined}
      member={member}
      teamHref="#/team"
      onLogout={() => undefined}
      {...props}
    />
  );

  test("the needs-you count disappears at zero (no 0)", () => {
    const { container, rerender } = render(rail());
    expect(container.querySelector(".qx-dot")).toBeNull();
    rerender(rail({ needsYou: 4 }));
    expect(screen.getByLabelText("4 cases need you")).toHaveTextContent("4");
    expect(screen.getByRole("link", { name: /Cases/ })).toHaveAttribute("aria-current", "page");
  });

  test("the account menu lists other companies only when there are some; AI cost for admins only", () => {
    const { rerender } = render(rail({ aiCostToday: 0.4812 }));
    fireEvent.click(screen.getByRole("button", { name: /Account: Alexis Rivera/ }));
    expect(screen.queryByText(/Switch to/)).toBeNull();
    expect(screen.getByText("$0.4812")).toBeInTheDocument();
    rerender(rail({ aiCostToday: 0.4812, member: { ...member, role: "buyer" }, otherCompanies: [{ id: "p", name: "Empaques del Pacífico" }] }));
    expect(screen.getByRole("menuitem", { name: "Switch to Empaques del Pacífico" })).toBeInTheDocument();
    expect(screen.queryByText("$0.4812")).toBeNull();
  });

  test("the top bar always shows the email mode and the copyable agent address", () => {
    render(<TopBar title="Cases" mode="demo" agentAddress="pa-alexis@quoly.app" offline="20:44" />);
    expect(screen.getByText("Demo · suppliers simulated")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy the agent address pa-alexis@quoly.app" })).toBeInTheDocument();
    expect(screen.getByText(/Offline · last update 20:44/)).toBeInTheDocument();
  });
});

describe("assistant", () => {
  test("an expired decision cannot be confirmed", () => {
    render(<ProposalCard heading="Decision · Approve the PO" status="expired" summary="PO to Acme" actions={<Button>Approve and send</Button>} />);
    expect(screen.getByText(/Expired — the draft changed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve and send" })).toBeNull();
  });
});
