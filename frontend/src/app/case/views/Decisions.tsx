import { useState } from "react";
import {
  AgentField, Amount, Button, Id, MailPreview, Missing, Table, TextArea, Tile, format,
} from "../../../design-system";
import { ActionBar, RfqTerms, TwoColumns, useAction } from "../parts";
import { currentRfq, lastChange, lastQuestions, supplierName } from "../model";
import * as actions from "../api";
import type { RequestItem } from "../types";
import type { ViewProps } from "./Status";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** C: send questions to the requester (CASE-02, 02b). */
export function Questions({ detail, now, refresh, open }: ViewProps) {
  const q = lastQuestions(detail);
  const request = detail.case.purchase_request;
  const [to, setTo] = useState("");
  const { run, running } = useAction(refresh);
  if (!q) return null;
  const unknown = !q.to;
  const missingTo = unknown && !EMAIL.test(to.trim());
  const item = request.items[0];
  return (
    <TwoColumns
      main={
        <>
          <section className="qx-col" style={{ gap: 8 }}>
            <div style={{ marginBottom: 8 }}>
              <AgentField state="you" />
            </div>
            <span className="qx-label">Before asking suppliers</span>
            <h1 className="qx-h1" style={{ fontSize: 36, lineHeight: "42px" }}>
              {q.needed.length === 1 ? "1 detail is missing" : `${q.needed.length} details are missing`}
            </h1>
            <span className="qx-lede" style={{ fontSize: 15, lineHeight: "22px" }}>
              The agent can’t draft the RFQ yet. It wrote these questions for the requester.
            </span>
          </section>
          <ul className="qx-notes" style={{ gap: 10 }}>
            {q.needed.map((n) => (
              <li key={n}>
                <span>{n}</span>
              </li>
            ))}
          </ul>
          <section aria-label="Request" style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: 10 }}>
            <Tile label="Requester" value={request.requester ?? <Missing>unknown</Missing>} note={request.department ?? undefined} />
            <Tile
              label="Deliver to"
              value={request.delivery_site ?? <Missing />}
              note={request.required_by ? `required ${format.day(request.required_by, now)}` : <span className="qx-miss" style={{ fontSize: 12 }}>date missing</span>}
            />
            {item && (
              <Tile
                label={request.items.length > 1 ? `Items · ${request.items.length}` : "Item"}
                value={item.description}
                note={item.quantity == null ? <span className="qx-miss" style={{ fontSize: 12 }}>quantity missing</span> : format.quantity(item.quantity, item.unit)}
              />
            )}
          </section>
          {detail.can_correct && (
            <ActionBar note="Already have the answers? Type them in.">
              <Button onClick={() => open("correct")}>Correct the request</Button>
            </ActionBar>
          )}
        </>
      }
      side={
        <>
          <MailPreview
            fill
            title="What the requester receives"
            to={
              unknown ? (
                <input
                  className={`qx-in${missingTo && to ? " qx-in--err" : ""}`}
                  type="email"
                  aria-label="Requester email"
                  placeholder="requester@yourcompany.com"
                  value={to}
                  onChange={(e) => setTo(e.target.value)}
                  style={{ fontFamily: "var(--font-mono)", fontSize: 13 }}
                />
              ) : (
                <Id ink>{q.to}</Id>
              )
            }
            subject={q.subject}
            body={q.body}
          />
          <section className="qx-col" style={{ gap: 10 }}>
            {unknown && <span className="qx-hint qx-hint--err">The requester’s email is unknown. Type it to send; it’s remembered for next time.</span>}
            <Button
              variant="go"
              icon="send"
              block
              disabled={missingTo}
              busy={running === "send"}
              onClick={() => run("send", () => actions.sendQuestions(detail.case.case_id, unknown ? to.trim() : null), "Questions sent to the requester")}
            >
              Approve and send
            </Button>
          </section>
        </>
      }
    />
  );
}

/** The items table of an RFQ or a request (#, description, specifications, quantity, unit). */
export function ItemsTable({ items }: { items: RequestItem[] }) {
  return (
    <Table
      caption="Items"
      rows={items}
      rowKey={(_, i) => String(i)}
      columns={[
        { key: "n", header: "#", cell: (_, i) => i + 1, width: "6%" },
        { key: "d", header: "Description", cell: (r) => r.description, emphasis: true, width: "30%" },
        { key: "s", header: "Specifications", cell: (r) => r.specifications || <Missing>none</Missing>, width: "40%" },
        { key: "q", header: "Quantity", cell: (r) => (r.quantity == null ? <Missing /> : format.quantity(r.quantity)), numeric: true, width: "12%" },
        { key: "u", header: "Unit", cell: (r) => r.unit ?? <Missing />, width: "12%" },
      ]}
    />
  );
}

/** B: approve the RFQ (CASE-09, 09b, 09c; reject opens 09d). */
export function ApproveRfq({ detail, now, refresh, open }: ViewProps) {
  const rfq = currentRfq(detail);
  const change = lastChange(detail, "RFQ");
  const [changing, setChanging] = useState(false);
  const [comment, setComment] = useState("");
  const { run, running } = useAction(refresh);
  if (!rfq) return null;
  const id = detail.case.case_id;
  const n = rfq.supplier_ids.length;
  const firstSubject = Object.values(detail.outgoing.rfq?.subjects ?? {})[0] ?? "";
  return (
    <TwoColumns
      main={
        <>
          <section style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: "16px 32px", alignItems: "end" }}>
            <div className="qx-col" style={{ gap: 8 }}>
              <span className="qx-label">Request for quotation to</span>
              <h1 className="qx-h1" style={{ fontSize: 36, lineHeight: "42px" }}>{format.plural(n, "supplier")}</h1>
            </div>
            <div className="qx-col" style={{ gap: 6, alignItems: "flex-end", textAlign: "right" }}>
              <span className="qx-label">Answer by {format.day(rfq.response_deadline, now)}</span>
              <Amount value={rfq.items.length || detail.case.purchase_request.items.length} unit={(rfq.items.length || detail.case.purchase_request.items.length) === 1 ? "item" : "items"} size={72} />
            </div>
          </section>
          {change && (
            <section className="qx-quote qx-col" style={{ gap: 8 }}>
              <span className="qx-label">
                You asked for changes · {format.day(change.at, now)} · {format.time(change.at)}
              </span>
              <span>“{change.comment}”</span>
              {change.note && (
                <span className="qx-row" style={{ gap: 10, alignItems: "flex-start" }}>
                  <AgentField state="done" />
                  <span>{change.note}</span>
                </span>
              )}
            </section>
          )}
          <section aria-label="Suppliers" style={{ display: "grid", gridTemplateColumns: `repeat(${Math.min(n, 4)}, minmax(0, 1fr))`, gap: 10 }}>
            {rfq.supplier_ids.map((sid) => (
              <div key={sid} className="qx-tile" style={{ padding: "12px 14px" }}>
                <b style={{ fontSize: 14 }}>{supplierName(detail, sid)}</b>
                <Id>{detail.supplier_info[sid]?.email ?? sid}</Id>
              </div>
            ))}
          </section>
          <RfqTerms detail={detail} now={now} />
          <section>
            <h2 className="qx-h3" style={{ marginBottom: 12 }}>Items</h2>
            <ItemsTable items={rfq.items.length ? rfq.items : detail.case.purchase_request.items} />
          </section>
          {detail.can_correct && (
            <ActionBar note="Possible until the RFQ is sent.">
              <Button onClick={() => open("correct")}>Correct the request</Button>
            </ActionBar>
          )}
        </>
      }
      side={
        <>
          <MailPreview
            fill
            title="What each supplier receives"
            to={<Id ink>{n === 1 ? "1 supplier" : `${n} suppliers, one email each`}</Id>}
            subject={n > 1 ? `${firstSubject.replace(/ — .*$/, "")} — (each supplier’s name)` : firstSubject}
            body={detail.outgoing.rfq?.body ?? rfq.message_body}
          />
          {changing ? (
            <section className="qx-col" style={{ gap: 12 }}>
              <TextArea
                label="What should the agent change?"
                note="Required"
                placeholder="For example: ask for prices per 100 pieces."
                hint="The agent redrafts the RFQ and brings it back for your approval."
                value={comment}
                autoFocus
                onChange={(e) => setComment(e.target.value)}
              />
              <div className="qx-row" style={{ gap: 8 }}>
                <Button
                  variant="ink"
                  disabled={!comment.trim()}
                  busy={running === "changes"}
                  onClick={async () => {
                    if (await run("changes", () => actions.requestRfqChanges(id, comment.trim()), "Sent to the agent: it is redoing the RFQ")) setChanging(false);
                  }}
                >
                  Send to the agent
                </Button>
                <Button variant="ghost" onClick={() => setChanging(false)}>Cancel</Button>
              </div>
            </section>
          ) : (
            <section className="qx-col" style={{ gap: 12 }}>
              <Button variant="go" icon="send" block busy={running === "approve"} onClick={() => run("approve", () => actions.approveRfq(id), "RFQ approved: sending it to the suppliers")}>
                Approve and send to {format.plural(n, "supplier")}
              </Button>
              <div className="qx-row" style={{ gap: 4, margin: "-4px -12px 0" }}>
                <Button variant="ghost" style={{ height: 36, padding: "0 12px" }} onClick={() => setChanging(true)}>
                  Request changes
                </Button>
                <Button variant="danger" style={{ height: 36, padding: "0 12px", marginLeft: "auto" }} onClick={() => open("rejectRfq")}>
                  Reject
                </Button>
              </div>
            </section>
          )}
        </>
      }
    />
  );
}
