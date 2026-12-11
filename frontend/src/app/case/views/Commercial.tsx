import { useState } from "react";
import {
  Amount, Logo, Button, CompareBars, FileChip, Figure, Id, LinkButton, MailPreview, Missing, Notes, Seg, Situation, Table,
  TextArea, Tile, format,
} from "../../../design-system";
import { ActionBar, Fold, TwoColumns, useAction } from "../parts";
import { currentPo, currentRfq, issueText, lastChange, poSplit, replies, type ReplyKind } from "../model";
import * as actions from "../api";
import type { ComparisonRow } from "../types";
import type { ViewProps } from "./Status";

const REPLY: Record<ReplyKind, { kind: "done" | "wait" | "bad" | "off"; word: string }> = {
  valid: { kind: "done", word: "Replied · valid" },
  unread: { kind: "bad", word: "Could not be read" },
  declined: { kind: "off", word: "Declined to quote" },
  waiting: { kind: "wait", word: "Waiting" },
};

/** H: waiting for quotes, with the secondary actions (CASE-12, 12b). */
export function Quotes({ detail, now, open }: ViewProps) {
  const rfq = currentRfq(detail);
  const rows = replies(detail);
  if (!rfq) return null;
  const received = rows.filter((r) => r.reply !== "waiting").length;
  const days = Math.round((new Date(`${rfq.response_deadline}T00:00`).getTime() - new Date(now.toDateString()).getTime()) / 86400000);
  const comparable = (detail.case.comparison?.rows ?? []).filter((r) => r.rank != null).sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
  const max = Math.max(...comparable.map((r) => r.total ?? 0), 1);
  return (
    <TwoColumns
      sideWidth={400}
      main={
        <>
          <section style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: "16px 32px", alignItems: "end" }}>
            <div className="qx-col" style={{ gap: 8 }}>
              <span className="qx-label">Waiting for quotes</span>
              <h1 className="qx-h1" style={{ fontSize: 36, lineHeight: "42px" }}>
                {received ? `${received} of ${rows.length} suppliers replied` : "No replies yet"}
              </h1>
            </div>
            <div className="qx-col" style={{ gap: 6, alignItems: "flex-end", textAlign: "right" }}>
              <span className="qx-label">Closes {format.day(rfq.response_deadline, now)}</span>
              {days > 0 ? <Amount value={days} unit={days === 1 ? "day left" : "days left"} size={72} /> : <Amount value={days === 0 ? "today" : "passed"} size={72} />}
            </div>
          </section>
          <Seg parts={rows.map((r) => ({ kind: r.reply === "waiting" ? ("rest" as const) : ("on" as const) }))} label={`${received} of ${rows.length} replied`} />
          <Table
            caption="Replies"
            rows={rows}
            rowKey={(r) => r.id}
            columns={[
              {
                key: "s",
                header: "Supplier",
                width: "40%",
                cell: (r) => (
                  <>
                    <span className="k" style={{ color: "var(--ink)", fontWeight: 500 }}>{r.name}</span>
                    <span className="qx-meta" style={{ display: "block" }}>{r.email}</span>
                  </>
                ),
              },
              { key: "r", header: "Reply", width: "22%", cell: (r) => <Situation kind={REPLY[r.reply].kind}>{REPLY[r.reply].word}</Situation> },
              { key: "t", header: "Received", width: "20%", cell: (r) => (r.received ? `${format.day(r.received, now)} · ${format.time(r.received)}` : "—") },
              { key: "v", header: `Total ${rfq.currency}`, numeric: true, width: "18%", cell: (r) => format.money(r.total) },
            ]}
          />
          <ActionBar note={received ? undefined : "Nothing to compare yet."}>
            {detail.can_add_quote && <Button onClick={() => open("addQuote")}>Add a quote</Button>}
            {detail.can_invite && <Button onClick={() => open("invite")}>Invite more suppliers</Button>}
            {detail.can_close_reception && (
              <Button disabled={!received} onClick={() => open("closeReception")}>
                Close reception now
              </Button>
            )}
          </ActionBar>
        </>
      }
      side={
        <section className="qx-card qx-col" style={{ padding: "20px 22px", gap: 14 }}>
          <div className="qx-row qx-between">
            <h2 className="qx-h3">{comparable.length ? "Comparison · draft" : "Comparison"}</h2>
            {comparable.length > 0 && <span className="qx-meta">updates with each quote</span>}
          </div>
          {comparable.length ? (
            <>
              <CompareBars rows={comparable.map((r, i) => ({ name: r.supplier_name, figure: format.money(r.total), percent: ((r.total ?? 0) / max) * 100, best: i === 0 }))} />
              <span className="qx-meta">
                You can choose once reception closes: when all {rows.length} reply, on {format.day(rfq.response_deadline, now)}, or if you close it now.
              </span>
            </>
          ) : (
            <span className="qx-meta">It starts with the first valid quote.</span>
          )}
        </section>
      }
    />
  );
}

function VsHistory({ row }: { row: ComparisonRow }) {
  const h = row.history[0];
  if (!h || h.vs_median_pct == null) return <span className="qx-meta">—</span>;
  const cls = h.vs_median_pct <= -2 ? "qx-down" : h.vs_median_pct >= 5 ? "qx-up" : "";
  return (
    <>
      <span className={`${cls} qx-num`}>{format.vsMedian(h.vs_median_pct)}</span>
    </>
  );
}

/** E: choose a supplier (CASE-15, 15b, 15c, 15d). */
export function Choose({ detail, now, refresh, open }: ViewProps) {
  const cmp = detail.case.comparison;
  const ranked = (cmp?.rows ?? []).filter((r) => r.rank != null).sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
  const others = (cmp?.rows ?? []).filter((r) => r.rank == null);
  const [picked, setPicked] = useState(ranked[0]?.supplier_id ?? "");
  const [reason, setReason] = useState("");
  const { run, running } = useAction(refresh);
  if (!cmp || !ranked.length) return null;
  const best = ranked[0];
  const choice = ranked.find((r) => r.supplier_id === picked) ?? best;
  const notFirst = choice.rank !== 1;
  const replies = detail.case.quotes.reduce((ids, q) => ids.add(q.supplier_id), new Set<string>()).size;
  const base = cmp.history[0];
  const files = detail.files.filter((f) => !/^PO-/i.test(f));
  const declined = (r: ComparisonRow) => r.reasons.some((x) => x.flag === "DECLINED");
  return (
    <TwoColumns
      sideWidth={400}
      main={
        <>
          <section style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: "20px 32px", alignItems: "end" }}>
            <div className="qx-col" style={{ gap: 8 }}>
              <span className="qx-label">
                Best of {format.plural(replies, "reply", "replies")}, {ranked.length} comparable · price {Math.round(cmp.weights.price * 100)}% · lead time {Math.round(cmp.weights.lead_time * 100)}%
              </span>
              <h1 className="qx-h1" style={{ fontSize: 36, lineHeight: "42px" }}>{best.supplier_name}</h1>
              <label className="qx-check" style={{ alignItems: "center", color: "var(--graphite)" }}>
                <input
                  type="radio"
                  name="supplier"
                  aria-label={`Choose ${best.supplier_name}`}
                  checked={picked === best.supplier_id}
                  onChange={() => setPicked(best.supplier_id)}
                  style={{ width: 16, height: 16, accentColor: "var(--ink)" }}
                />
                <span>Rank 1 · recommended{picked !== best.supplier_id ? " · not selected" : ""}</span>
              </label>
              {best.warnings.map((w) => (
                <span key={w.flag} className="qx-flag">{issueText(w)}</span>
              ))}
            </div>
            <div className="qx-col" style={{ gap: 6, alignItems: "flex-end", textAlign: "right" }}>
              <span className="qx-label">{best.extra_costs ? `Total, incl. extra ${format.money(best.extra_costs)}` : "Total"}</span>
              <Amount value={format.money(best.total)} unit={best.currency ?? cmp.currency} size={72} />
            </div>
            <div className="qx-row" style={{ gridColumn: "1 / -1", gap: 40 }}>
              <div className="qx-col" style={{ gap: 0 }}>
                <Figure>{format.leadTime(best.lead_time_days)}</Figure>
                <span className="qx-meta">lead time · {best.on_time === false ? "late" : best.on_time ? "on time" : "date unknown"}</span>
              </div>
              <div className="qx-col" style={{ gap: 0 }}>
                <Figure>{format.score(best.score)}</Figure>
                <span className="qx-meta">score</span>
              </div>
              {best.history[0]?.vs_median_pct != null && (
                <div className="qx-col" style={{ gap: 0 }}>
                  <span className={`qx-fig ${best.history[0].vs_median_pct <= -2 ? "qx-down" : best.history[0].vs_median_pct >= 5 ? "qx-up" : ""}`}>{format.signedPct(best.history[0].vs_median_pct)}</span>
                  <span className="qx-meta">vs median of past purchases</span>
                </div>
              )}
            </div>
          </section>
          {ranked.length > 1 && (
            <section className="qx-col" style={{ gap: 10 }}>
              <h2 className="qx-h3">Other quotes</h2>
              <div className="qx-twrap">
                <table className="qx-t" style={{ width: "100%" }}>
                  <thead>
                    <tr>
                      <th style={{ width: "5%" }} />
                      <th style={{ width: "8%" }}>Rank</th>
                      <th style={{ width: "32%" }}>Supplier</th>
                      <th className="r" style={{ width: "16%", textAlign: "right" }}>Total {cmp.currency}</th>
                      <th className="r" style={{ width: "15%", textAlign: "right" }}>Lead time</th>
                      <th className="r" style={{ width: "8%", textAlign: "right" }}>Score</th>
                      <th className="r" style={{ width: "16%", textAlign: "right" }}>Vs past</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ranked.slice(1).map((r) => (
                      <tr key={r.supplier_id} onClick={() => setPicked(r.supplier_id)} style={{ cursor: "pointer" }}>
                        <td>
                          <input
                            type="radio"
                            name="supplier"
                            aria-label={`Choose ${r.supplier_name}`}
                            checked={r.supplier_id === picked}
                            onChange={() => setPicked(r.supplier_id)}
                            style={{ width: 16, height: 16, accentColor: "var(--ink)" }}
                          />
                        </td>
                        <td>
                          <span className="qx-num" style={{ color: "var(--muted)" }}>{r.rank}</span>
                        </td>
                        <td>
                          <span className="k" style={{ color: "var(--ink)", fontWeight: 500 }}>{r.supplier_name}</span>
                          {r.warnings.map((w) => (
                            <span key={w.flag} className="qx-meta" style={{ display: "block", fontWeight: 400 }}>
                              <span className="qx-flag">{issueText(w)}</span>
                            </span>
                          ))}
                        </td>
                        <td className="r" style={{ textAlign: "right" }}>{format.money(r.total)}</td>
                        <td className="r" style={{ textAlign: "right" }}>
                          {format.leadTime(r.lead_time_days)} · {r.on_time === false ? <span className="qx-flag">Late</span> : r.on_time ? "on time" : "unknown"}
                        </td>
                        <td className="r" style={{ textAlign: "right" }}>{format.score(r.score)}</td>
                        <td className="r" style={{ textAlign: "right" }}>
                          <VsHistory row={r} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          {others.length > 0 && (
            <Fold
              label="Not comparable"
              line={`${format.plural(others.length, "reply", "replies")}, no rank and no choice`}
              show="Show why"
              hide="Hide"
              rows={others.map((r) => ({
                key: r.supplier_id,
                left: <span>{r.supplier_name}</span>,
                right: (
                  <span style={{ fontWeight: 400, textAlign: "right" }}>
                    <Situation kind={declined(r) ? "off" : "bad"}>{r.reasons.map(issueText).join(" · ") || "Not comparable"}</Situation>
                  </span>
                ),
              }))}
            />
          )}
          <ActionBar note="Either one redoes the comparison.">
            {detail.can_add_quote && <Button onClick={() => open("addQuote")}>Add a quote</Button>}
            {detail.can_invite && <Button onClick={() => open("invite")}>Invite more suppliers</Button>}
          </ActionBar>
        </>
      }
      side={
        <>
          <section className="qx-card qx-col" style={{ padding: "20px 22px", gap: 14 }}>
            <div className="qx-col" style={{ gap: 6 }}>
              <span className="qx-label">Summary</span>
              <p style={{ margin: 0, fontSize: 15, lineHeight: "22px" }}>{cmp.summary}</p>
            </div>
            <div className="qx-col" style={{ gap: 8, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
              <span className="qx-label">Past purchases of this item</span>
              {base && base.n ? (
                <div className="qx-row" style={{ gap: 28, flexWrap: "wrap" }}>
                  <div className="qx-col" style={{ gap: 0 }}>
                    <Figure>{format.money(base.median)}</Figure>
                    <span className="qx-meta">median of {base.n} · {base.currency} / {base.unit ?? "unit"}</span>
                  </div>
                  <div className="qx-col" style={{ gap: 0 }}>
                    <Figure>{format.money(base.last_price)}</Figure>
                    <span className="qx-meta">last · {format.day(base.last_date, now)} · {base.last_supplier ?? "—"}</span>
                  </div>
                </div>
              ) : (
                <span className="qx-meta">No comparable past purchases yet.</span>
              )}
            </div>
            {files.length > 0 && (
              <div className="qx-row" style={{ gap: 8, paddingTop: 14, borderTop: "1px solid var(--border)", flexWrap: "wrap" }}>
                {files.map((f) => (
                  <FileChip key={f} name={f} href={actions.fileHref(detail.case.case_id, f)} compact />
                ))}
              </div>
            )}
          </section>
          <div className="qx-grow" />
          <section className="qx-col" style={{ gap: 12 }}>
            {notFirst && (
              <TextArea
                label={`Why ${choice.supplier_name} instead of #1?`}
                note="Required"
                placeholder="For example: production confirmed the date can move."
                hint="Recorded with your name on the case."
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            )}
            {ranked.length < detail.min_quotes && (
              <Notes
                heading="Minimum not reached"
                notes={[{ title: `${ranked.length} of ${detail.min_quotes}.`, text: `The company asks for at least ${detail.min_quotes} comparable quotes. You can still choose, or invite more suppliers.` }]}
              />
            )}
            <Button
              variant="go"
              block
              disabled={notFirst && !reason.trim()}
              busy={running === "choose"}
              onClick={() => run("choose", () => actions.choose(detail.case.case_id, choice.supplier_id, notFirst ? reason.trim() : null), "Supplier chosen: drafting the PO")}
            >
              Choose {choice.supplier_name} and draft the PO
            </Button>
            <span className="qx-meta" style={{ textAlign: "center" }}>The agent drafts the PO. You approve it before anything is sent.</span>
          </section>
        </>
      }
    />
  );
}

/** F: approve the purchase order (CASE-17, 17b; reject opens a dialog). */
export function ApprovePo({ detail, now, refresh, open }: ViewProps) {
  const po = currentPo(detail);
  const change = lastChange(detail, "PO");
  const [changing, setChanging] = useState(false);
  const [comment, setComment] = useState("");
  const { run, running } = useAction(refresh);
  if (!po) return null;
  const id = detail.case.case_id;
  const split = poSplit(detail);
  const out = detail.outgoing.po;
  const warnings = po.warnings.map((w) => ({ text: issueText(w) }));
  return (
    <TwoColumns
      main={
        <>
          <section style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: "16px 32px", alignItems: "end" }}>
            <div className="qx-col" style={{ gap: 8 }}>
              <span className="qx-label">
                Purchase order <Id ink>{po.po_number}</Id> to
              </span>
              <h1 className="qx-h1" style={{ fontSize: 36, lineHeight: "42px" }}>{po.supplier_name}</h1>
              <Id>{out?.to ?? po.supplier_email}</Id>
            </div>
            <div className="qx-col" style={{ gap: 6, alignItems: "flex-end", textAlign: "right" }}>
              <span className="qx-label">Total</span>
              <Amount value={format.money(po.total)} unit={po.total != null ? po.currency : undefined} size={56} />
            </div>
            <div className="qx-col" style={{ gap: 8, gridColumn: "1 / -1" }}>
              <Seg parts={split.filter((s) => s.amount).map((s, i) => ({ kind: i === 0 ? ("on" as const) : ("mid" as const), weight: s.amount ?? 0 }))} />
              <div className="qx-row" style={{ gap: 20, fontSize: 13, color: "var(--graphite)", flexWrap: "wrap" }}>
                {split.map((s) => (
                  <span key={s.label}>
                    {s.label} <b className="qx-num" style={{ fontWeight: 500 }}>{format.money(s.amount)}</b>
                  </span>
                ))}
              </div>
            </div>
          </section>
          {change && (
            <section className="qx-quote qx-col" style={{ gap: 8 }}>
              <span className="qx-label">You asked for changes · {format.day(change.at, now)} · {format.time(change.at)}</span>
              <span>“{change.comment}”</span>
              {change.note && (
                <span className="qx-row" style={{ gap: 10, alignItems: "flex-start", color: "var(--graphite)", flexWrap: "nowrap" }}>
                  <span style={{ flex: "none" }}>
                    <Logo kind="symbol" size={20} decorative />
                  </span>
                  <span>{change.note}</span>
                </span>
              )}
            </section>
          )}
          <section aria-label="Commercial terms" className="qx-tiles">
            <Tile label="Deliver to" value={po.delivery_site} note={`required ${format.day(po.required_by, now)}`} />
            <Tile label="Incoterm" value={po.incoterm ?? "—"} />
            <Tile label="Payment" value={po.payment_terms ?? "—"} />
            <Tile label="Lead time" value={format.leadTime(po.lead_time_days)} flag={po.lead_time_days == null ? <span className="qx-flag">Unknown: can’t tell if it’s on time</span> : undefined} />
            <Tile label="Cost center" value={po.cost_center ?? "—"} />
          </section>
          <section>
            <div className="qx-row qx-between" style={{ marginBottom: 12 }}>
              <h2 className="qx-h3">Lines</h2>
              <span className="qx-meta">Prices and terms come from the chosen quote</span>
            </div>
            <Table
              caption="Lines"
              rows={[...po.lines.map((l) => ({ kind: "line" as const, l })), ...po.extra_costs.map((x) => ({ kind: "extra" as const, x }))]}
              rowKey={(r, i) => `${r.kind}-${i}`}
              columns={[
                { key: "n", header: "#", width: "6%", cell: (r) => (r.kind === "line" ? r.l.rfq_item : "") },
                { key: "d", header: "Item", cell: (r) => (r.kind === "line" ? <span className="k" style={{ color: "var(--ink)", fontWeight: 500 }}>{r.l.description}</span> : r.x.description || r.x.kind.toLowerCase()) },
                { key: "q", header: "Quantity", numeric: true, cell: (r) => (r.kind === "line" ? (r.l.quantity == null ? <Missing /> : format.quantity(r.l.quantity, r.l.unit)) : "") },
                { key: "p", header: "Unit price", numeric: true, cell: (r) => (r.kind === "line" ? format.money(r.l.unit_price) : "") },
                { key: "t", header: "Line total", numeric: true, cell: (r) => (r.kind === "line" ? format.money(r.l.line_total) : format.money(r.x.amount)) },
              ]}
              footer={{ d: <b>Total</b>, t: <b>{format.money(po.total, po.currency)}</b> }}
            />
          </section>
        </>
      }
      side={
        <>
          <MailPreview
            fill
            title="What the supplier receives"
            to={<Id ink>{out?.to ?? po.supplier_email}</Id>}
            subject={out?.subject ?? po.po_number}
            body={out?.body ?? ""}
            files={undefined}
          />
          <div className="qx-row" style={{ gap: 8, flexWrap: "wrap" }}>
            {detail.po_formats.map((f) => (
              <LinkButton key={f} href={actions.poDraftHref(id, f)} icon="download" size="s">
                Draft PO ({f})
              </LinkButton>
            ))}
            <span className="qx-meta">draft PO · attached on send</span>
          </div>
          {changing ? (
            <section className="qx-col" style={{ gap: 12 }}>
              <TextArea
                label="What should the agent change in the message?"
                note="Required"
                placeholder="For example: ask them to deliver before noon."
                hint="Changes the message only. Prices and terms come from the quote."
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
                    if (await run("changes", () => actions.requestPoChanges(id, comment.trim()), "Rewriting the PO message")) setChanging(false);
                  }}
                >
                  Send to the agent
                </Button>
                <Button variant="ghost" onClick={() => setChanging(false)}>Cancel</Button>
              </div>
            </section>
          ) : (
            <section className="qx-col" style={{ gap: 12 }}>
              <Notes notes={warnings} />
              <Button variant="go" icon="send" block busy={running === "approve"} onClick={() => run("approve", () => actions.approvePo(id), "PO approved: sending it")}>
                Approve and send the PO
              </Button>
              <div className="qx-row" style={{ gap: 4, margin: "-4px -12px 0", flexWrap: "wrap" }}>
                <Button variant="ghost" style={{ height: 36, padding: "0 12px" }} onClick={() => setChanging(true)}>
                  Request changes
                </Button>
                <Button
                  variant="ghost"
                  style={{ height: 36, padding: "0 12px" }}
                  busy={running === "another"}
                  onClick={() => run("another", () => actions.chooseAnother(id), "Back to the comparison: choose another supplier")}
                >
                  Choose another supplier
                </Button>
                <Button variant="danger" style={{ height: 36, padding: "0 12px", marginLeft: "auto" }} onClick={() => open("rejectPo")}>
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
