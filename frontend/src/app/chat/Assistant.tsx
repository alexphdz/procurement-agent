import { Fragment, useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import {
  AgentOrb, Amount, Button, Checkbox, FileChip, Flag, Icon, IconButton, Id, KeyValue, Logo, Situation, TextArea, format, useToast,
  type ProposalStatus,
} from "../../design-system";
import { api, ApiError, post } from "../api";
import { caseHref } from "../cases";

// ---- API (web/api.py, Phase 17) ----------------------------------------------------------------

interface Proposal {
  id: string;
  case_id: string;
  action: string;
  kind: "action" | "decision" | "files";
  summary: string;
  facts: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  status: "PENDING" | "CONFIRMED" | "DONE" | "FAILED" | "CANCELLED" | "EXPIRED";
  result: string;
}

export interface ChatMessage {
  id: string;
  at: string;
  role: "buyer" | "agent" | "system";
  text: string;
  focus: string | null;
  proposal: Proposal | null;
}

const getChat = (focus: string | null) =>
  api<{ messages: ChatMessage[]; thinking: boolean }>(`/api/chat${focus ? `?focus=${encodeURIComponent(focus)}` : ""}`);
const startOver = (focus: string | null) => post("/api/chat/new", { focus });
const sendChat = (text: string, focus: string | null) => post("/api/chat", { text, focus });
const confirm = (id: string, decided: Record<string, string>) => post(`/api/chat/proposals/${id}/confirm`, decided);
const cancel = (id: string) => post(`/api/chat/proposals/${id}/cancel`);

export const EXAMPLES = ["What needs me today?", "Which suppliers have not replied yet?", "Why is the second supplier ranked below?", "How much have we spent on AI?"];

const STATUS: Record<Proposal["status"], ProposalStatus> = {
  PENDING: "pending",
  CONFIRMED: "running",
  DONE: "done",
  FAILED: "failed",
  CANCELLED: "cancelled",
  EXPIRED: "expired",
};

/** **bold** is the only formatting an answer may carry; everything else stays plain text. */
export function Rich({ text }: { text: string }) {
  const parts = text.split(/\*\*(.+?)\*\*/g);
  return (
    <>
      {parts.map((part, i) => (i % 2 ? <b key={i}>{part}</b> : <Fragment key={i}>{part}</Fragment>))}
    </>
  );
}

// ---- Panel ------------------------------------------------------------------------------------

interface AssistantProps {
  /** The case on screen, if any: the default focus. */
  caseId: string | null;
  onClose: () => void;
}

/** The assistant beside the screen (§14, CHAT-01…14). It never approves or sends by itself. */
export function Assistant({ caseId, onClose }: AssistantProps) {
  const [data, setData] = useState<{ messages: ChatMessage[]; thinking: boolean } | null>(null);
  const [allCases, setAllCases] = useState(false);
  const [text, setText] = useState("");
  const [refused, setRefused] = useState<string | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const toast = useToast();
  const focus = caseId && !allCases ? caseId : null;

  // A new screen resets the focus to its case (§14.1).
  useEffect(() => setAllCases(false), [caseId]);

  // One conversation per case, and one about all cases: talk about one never leaks into another.
  const load = useCallback(async () => {
    try {
      setData(await getChat(focus));
    } catch {
      // offline: the frame says so
    }
  }, [focus]);
  useEffect(() => {
    setData(null);
    setRefused(null);
  }, [focus]);
  useEffect(() => {
    load();
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [load]);

  const count = data?.messages.length ?? 0;
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [count, data?.thinking]);

  const send = async (value: string) => {
    const message = value.trim();
    if (!message) return;
    try {
      await sendChat(message, focus);
      setText("");
      setRefused(null);
      load();
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) setRefused(error.message);
      else toast.show(error instanceof Error ? error.message : "The message could not be sent.", { kind: "err" });
    }
  };

  const newConversation = async () => {
    try {
      await startOver(focus);
      setRefused(null);
      load();
    } catch (error) {
      toast.show(error instanceof Error ? error.message : "Could not start over.", { kind: "err" });
    }
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(text);
    }
  };

  return (
    <aside className="qx qx-chatpanel" aria-label="Assistant">
      <header className="qx-col" style={{ padding: "18px 20px 14px", borderBottom: "1px solid var(--border)", gap: 8 }}>
        <div className="qx-row qx-between">
          <h2 className="qx-h3">Assistant</h2>
          <span className="qx-row" style={{ gap: 4 }}>
            {count > 0 && (
              <button type="button" className="qx-linkish" style={{ fontSize: 13, marginRight: 8 }} onClick={newConversation} disabled={data?.thinking}>
                New conversation
              </button>
            )}
            <IconButton icon="x" label="Close the assistant" onClick={onClose} style={{ width: 32, height: 32 }} />
          </span>
        </div>
        <div className="qx-row qx-between">
          <span className="qx-meta" style={{ fontSize: 13 }}>
            {focus ? (
              <>
                About <Id ink>{focus}</Id>
              </>
            ) : (
              "About all cases"
            )}
          </span>
          {caseId && (
            <button type="button" className="qx-linkish" style={{ fontSize: 13 }} onClick={() => setAllCases(!allCases)}>
              {allCases ? `Back to ${caseId}` : "Ask about all cases"}
            </button>
          )}
        </div>
      </header>
      <div ref={log} style={{ flex: 1, overflow: "auto", padding: 20, display: "flex", flexDirection: "column", gap: 16 }} aria-live="polite">
        {data && data.messages.length === 0 && !data.thinking && <Empty onAsk={send} />}
        {data?.messages.map((m) => <Message key={m.id} message={m} refresh={load} />)}
        {data?.thinking && (
          <span className="qx-row" style={{ gap: 10 }} role="status">
            <AgentOrb size="xs" />
            <span className="qx-meta" style={{ fontSize: 13 }}>The agent is thinking…</span>
          </span>
        )}
        {refused && (
          <span style={{ alignSelf: "flex-end" }}>
            <Flag>{refused}</Flag>
          </span>
        )}
      </div>
      <form
        className="qx-col"
        style={{ padding: "14px 20px 18px", borderTop: "1px solid var(--border)", gap: 6 }}
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <div className="qx-row" style={{ gap: 8, alignItems: "flex-end" }}>
          <textarea
            className="qx-in"
            style={{ minHeight: 44, height: 44 }}
            placeholder={focus ? "Ask about this case" : "Ask about your cases"}
            aria-label={focus ? "Ask about this case" : "Ask about your cases"}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKey}
          />
          <button type="submit" className="qx-iconbtn" aria-label="Send" title="Send" disabled={!text.trim() || data?.thinking} style={{ background: "var(--ink)", color: "var(--on-inverse)", flex: "none" }}>
            <Icon name="send" size="s" />
          </button>
        </div>
        <span className="qx-meta">Enter sends · Shift+Enter adds a line</span>
      </form>
    </aside>
  );
}

function Empty({ onAsk }: { onAsk: (q: string) => void }) {
  return (
    <div className="qx-col" style={{ gap: 12, marginTop: "auto" }}>
      <span className="qx-h3">Ask about your cases</span>
      <span className="qx-meta" style={{ fontSize: 13 }}>
        Actions are prepared as cards. Nothing changes until you confirm, and the assistant never approves or sends.
      </span>
      <div className="qx-col" style={{ gap: 8, alignItems: "flex-start" }}>
        {EXAMPLES.map((q) => (
          <button key={q} type="button" className="qx-pill" style={{ height: "auto", padding: "10px 14px", whiteSpace: "normal", textAlign: "left", borderRadius: 14 }} onClick={() => onAsk(q)}>
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}

function Message({ message: m, refresh }: { message: ChatMessage; refresh: () => void }) {
  const time = format.time(m.at);
  if (m.proposal) return <ProposalView proposal={m.proposal} refresh={refresh} />;
  if (m.role === "buyer") {
    return (
      <div className="qx-col" style={{ gap: 4, alignItems: "flex-end" }}>
        <div className="qx-bub">{m.text}</div>
        <span className="qx-age">{time}</span>
      </div>
    );
  }
  if (m.role === "system") {
    const failed = m.text.startsWith("✗");
    return failed ? (
      <span style={{ whiteSpace: "normal" }}>
        <Situation kind="bad">{m.text.replace(/^✗\s*/, "")}</Situation>
      </span>
    ) : (
      <span className="qx-meta" style={{ alignSelf: "center", textAlign: "center" }}>
        <Rich text={m.text} />
      </span>
    );
  }
  return (
    <div className="qx-ans">
      <span className="qx-row" style={{ gap: 8 }}>
        <Logo kind="symbol" size={16} decorative />
        <span className="qx-age">Agent · {time}</span>
      </span>
      <span style={{ whiteSpace: "pre-wrap" }}>
        <Rich text={m.text} />
      </span>
    </div>
  );
}

// ---- Cards ------------------------------------------------------------------------------------

const DECISION_TITLE: Record<string, string> = {
  approve_rfq: "Approve the RFQ",
  choose_supplier: "Choose a supplier",
  approve_po: "Approve the PO",
  send_questions: "Send questions",
};

function ProposalView({ proposal: p, refresh }: { proposal: Proposal; refresh: () => void }) {
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<string>(() => p.facts.rows?.find((r: { rank: number | null }) => r.rank === 1)?.supplier_id ?? "");
  const [reason, setReason] = useState("");
  const [to, setTo] = useState("");
  const toast = useToast();
  const status = STATUS[p.status];
  const caseLink = <a className="qx-id qx-id--ink" href={caseHref(p.case_id)}>{p.case_id}</a>;

  if (p.kind === "files") {
    return (
      <div className="qx-pcard">
        <span className="qx-label">Documents · {caseLink}</span>
        <div className="qx-row" style={{ gap: 6, flexWrap: "wrap" }}>
          {(p.facts.files ?? []).map((f: { name: string; url: string }) => (
            <FileChip key={f.url} name={f.name} href={f.url} compact />
          ))}
        </div>
      </div>
    );
  }

  const decide = async (yes: boolean) => {
    setBusy(true);
    try {
      if (yes) {
        const decided: Record<string, string> = {};
        if (p.action === "choose_supplier") {
          decided.supplier_id = picked;
          if (reason.trim()) decided.reason = reason.trim();
        }
        if (p.action === "send_questions" && to.trim()) decided.to = to.trim();
        await confirm(p.id, decided);
        toast.show("Confirmed: running in the background");
      } else {
        await cancel(p.id);
      }
    } catch (error) {
      toast.show(error instanceof Error ? error.message : "That did not work.", { kind: "err" });
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const pickedRow = p.facts.rows?.find((r: { supplier_id: string }) => r.supplier_id === picked);
  const needsReason = p.action === "choose_supplier" && pickedRow && pickedRow.rank !== 1;
  const needsTo = p.action === "send_questions" && !p.facts.to;
  const blocked = (needsReason && !reason.trim()) || (needsTo && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to.trim()));

  const decision = p.kind === "decision";
  const heading = decision ? `Decision · ${DECISION_TITLE[p.action] ?? p.action}` : "Proposed action";
  const confirmLabel = p.action === "choose_supplier" ? "Choose and draft the PO" : decision || p.action === "invite_suppliers" ? "Approve and send" : "Confirm";
  const sends = decision || p.action === "invite_suppliers";
  const word = status === "pending" && decision ? "Your turn" : undefined;

  return (
    <div className="qx-pcard" style={status === "expired" || status === "cancelled" || decision ? { borderColor: "var(--border-strong)" } : undefined}>
      <div className="qx-row qx-between">
        <span className="qx-label">
          {heading} · {caseLink}
        </span>
        <StatusWord status={status} word={word} />
      </div>
      {status === "expired" ? (
        <span className="qx-meta" style={{ fontSize: 13 }}>Expired — the draft changed. Open the case to see the current one.</span>
      ) : (
        <>
          {!decision && <b style={{ fontWeight: 500 }}>{p.summary}</b>}
          {decision && <DecisionFacts p={p} picked={picked} onPick={setPicked} />}
          {status === "pending" && needsReason && <TextArea label="Why not #1?" note="Required" placeholder="Reason" style={{ minHeight: 48 }} value={reason} onChange={(e) => setReason(e.target.value)} />}
          {status === "pending" && needsTo && (
            <input className="qx-in" type="email" aria-label="Requester email" placeholder="requester@company.com" value={to} onChange={(e) => setTo(e.target.value)} style={{ fontFamily: "var(--font-mono)", fontSize: 13 }} />
          )}
          {p.result && status !== "pending" && (status === "failed" ? <span className="qx-hint qx-hint--err">{p.result}</span> : <span className="qx-meta">{p.result}</span>)}
          {status === "pending" && (
            <div className="qx-row" style={{ gap: 8 }}>
              <Button variant={sends ? "go" : "ink"} style={{ height: 40, fontSize: 14 }} busy={busy} disabled={blocked} onClick={() => decide(true)}>
                {confirmLabel}
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => decide(false)}>
                {decision ? "Not now" : "Cancel"}
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function StatusWord({ status, word }: { status: ProposalStatus; word?: string }) {
  const map: Record<ProposalStatus, [Parameters<typeof Situation>[0]["kind"], string]> = {
    pending: ["you", "Pending"],
    running: ["work", "Running"],
    done: ["done", "Done"],
    failed: ["bad", "Failed"],
    cancelled: ["off", "Cancelled"],
    expired: ["off", "Expired"],
  };
  const [kind, text] = map[status];
  return <Situation kind={kind}>{word ?? text}</Situation>;
}

const note = (n: { flag?: string; detail?: string } | string) =>
  typeof n === "string" ? n : (n.flag ?? "").replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());

/** The exact content of a decision, in compact form (CHAT-09…12). */
function DecisionFacts({ p, picked, onPick }: { p: Proposal; picked: string; onPick: (id: string) => void }) {
  const f = p.facts;
  const items: ReactNode = (f.items ?? []).map((i: { description: string; quantity: number | null; unit: string | null }, n: number) => (
    <div key={n}>
      {n + 1} · {i.description} · {format.quantity(i.quantity, i.unit)}
    </div>
  ));
  if (p.action === "approve_rfq") {
    return (
      <>
        <dl className="qx-kv" style={{ gridTemplateColumns: "96px 1fr", fontSize: 13, gap: "4px 12px" }}>
          <dt>Suppliers</dt>
          <dd>{(f.suppliers ?? []).map((s: { name: string }) => s.name).join(", ")}</dd>
          <dt>Deliver to</dt>
          <dd>{f.delivery}</dd>
          <dt>Terms</dt>
          <dd>{f.terms}</dd>
          <dt>Answer by</dt>
          <dd>{format.day(f.response_deadline)}</dd>
          <dt>Items</dt>
          <dd>{items}</dd>
        </dl>
        <details>
          <summary style={{ cursor: "pointer", fontSize: 13, fontWeight: 500 }}>Specifications and message</summary>
          <div className="qx-col" style={{ gap: 8, marginTop: 8 }}>
            {(f.items ?? []).filter((i: { specifications: string | null }) => i.specifications).map((i: { description: string; specifications: string }, n: number) => (
              <span key={n} className="qx-meta">
                {i.description}: {i.specifications}
              </span>
            ))}
            <pre className="qx-plain qx-quote" style={{ fontSize: 13 }}>{f.message}</pre>
          </div>
        </details>
      </>
    );
  }
  if (p.action === "choose_supplier") {
    return (
      <div className="qx-col" style={{ gap: 0 }}>
        {(f.rows ?? []).map((r: { supplier_id: string; supplier: string; rank: number | null; total: number | null; currency: string | null; lead_time_days: number | null; notes: Array<{ flag: string } | string> }) => (
          <div key={r.supplier_id} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)", fontSize: 13 }}>
            <Checkbox type="radio" name={`pick-${p.id}`} checked={picked === r.supplier_id} disabled={r.rank == null || p.status !== "PENDING"} onChange={() => onPick(r.supplier_id)}>
              <span className="qx-row qx-between" style={{ gap: 12 }}>
                <span>
                  <b style={{ fontWeight: 500 }}>
                    {r.rank ?? "—"} · {r.supplier}
                  </b>
                  {r.notes.length > 0 && <span className="qx-flag" style={{ display: "flex" }}>{r.notes.map(note).join(" · ")}</span>}
                </span>
                <span className="qx-num" style={{ textAlign: "right" }}>
                  {format.money(r.total)}
                  <span className="qx-meta" style={{ display: "block" }}>{format.leadTime(r.lead_time_days)}</span>
                </span>
              </span>
            </Checkbox>
          </div>
        ))}
      </div>
    );
  }
  if (p.action === "approve_po") {
    return (
      <>
        <Amount value={format.money(f.total)} unit={f.currency} size={36} />
        <KeyValue
          items={[
            { label: "Supplier", value: f.supplier },
            { label: "Payment", value: f.payment_terms ?? "—" },
            { label: "Incoterm", value: f.incoterm ?? "—" },
            { label: "Lead time", value: format.leadTime(f.lead_time_days) },
            {
              label: "Lines",
              value: (f.lines ?? []).map((l: { description: string; quantity: number; unit: string; unit_price: number | null; line_total: number | null }, n: number) => (
                <div key={n}>
                  {format.quantity(l.quantity, l.unit)} × {format.money(l.unit_price)} = {format.money(l.line_total)}
                </div>
              )),
            },
          ]}
        />
        {(f.warnings ?? []).length > 0 && (
          <ul className="qx-notes">
            {(f.warnings as string[]).map((w) => (
              <li key={w}>
                <span>{w}</span>
              </li>
            ))}
          </ul>
        )}
        {f.draft_url && <FileChip name={`${f.po_number}-DRAFT.pdf`} href={f.draft_url} compact />}
      </>
    );
  }
  return (
    <>
      <span className="qx-meta" style={{ fontSize: 13 }}>
        To: {f.to ? <Id ink>{f.to}</Id> : "unknown — type it below"}
        <br />
        Subject: {f.subject}
      </span>
      <pre className="qx-plain qx-quote" style={{ fontSize: 13 }}>{f.body}</pre>
    </>
  );
}
