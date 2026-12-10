import { useState } from "react";
import {
  AgentField, Big, Button, Card as Panel, Figure, Flag, Id, LinkButton, PanelRow, PipelineTicks, Seg, Situation, format,
} from "../../design-system";
import type { Board, Card } from "../api";
import { breakdown, caseHref, deadlineWords, decisionButton, decisionFigures, home, rowFigure, situation, type Home as HomeView } from "../cases";
import { href } from "../route";

const sectionStyle = { display: "flex", flexDirection: "column", gap: 14, padding: "4px 0", minWidth: 0 } as const;

/** The title with "+ N more" in muted type. */
export function CaseTitle({ card }: { card: Card }) {
  return (
    <>
      {card.title_main}
      {card.more_items > 0 && <span style={{ color: "var(--muted)", fontWeight: 500 }}> + {card.more_items} more</span>}
    </>
  );
}

interface HomeProps {
  board: Board;
  onNewRequest: () => void;
  now?: Date;
}

/** Cases home (§8, HOME-01…04): what needs the buyer first, then how everything else is going. */
export function Home({ board, onNewRequest, now = new Date() }: HomeProps) {
  const view = home(board);
  if (view.empty) return <FirstUse address={board.buyer_address} onNewRequest={onNewRequest} />;
  const waiting = view.decisions.length > 0;
  return (
    <div className="qx-scroll" style={{ padding: "28px 40px" }}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(12, minmax(0, 1fr))", gridTemplateRows: "minmax(268px, auto) auto auto", gap: "24px 32px" }}>
        {waiting ? (
          <>
            <NeedsYou view={view} />
            <NextUp card={view.decisions[0]} now={now} />
          </>
        ) : (
          <NothingWaiting />
        )}
        <Working view={view} now={now} />
        <Pipeline view={view} />
        {waiting ? <Then cards={view.decisions.slice(1)} now={now} /> : <WaitingOnOthers cards={view.waitingOnOthers} now={now} />}
        <ToCheck cards={view.toCheck} now={now} />
      </div>
    </div>
  );
}

function NeedsYou({ view }: { view: HomeView }) {
  const n = view.decisions.length;
  const others = view.open.length - n;
  return (
    <section style={{ ...sectionStyle, gridColumn: "span 4", justifyContent: "space-between" }} aria-label="Needs you">
      <h2 className="qx-label" style={{ margin: 0 }}>Decisions waiting on you</h2>
      <div className="qx-row" style={{ alignItems: "flex-end", gap: 18 }}>
        <Big you size={136}>{n}</Big>
        <span className="qx-lede" style={{ paddingBottom: 8, fontSize: 16, lineHeight: "24px" }}>
          of {format.plural(view.open.length, "open case")}.
          {others > 0 && (
            <>
              <br />
              QUOMP is handling the other {others}.
            </>
          )}
        </span>
      </div>
      <div className="qx-col" style={{ gap: 10 }}>
        <Seg parts={[...view.decisions.map(() => ({ kind: "you" as const })), ...(others > 0 ? [{ kind: "rest" as const, weight: others }] : [])]} />
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "4px 16px", fontSize: 13, color: "var(--graphite)" }}>
          {breakdown(view.decisions).map((line) => (
            <span key={line}>{line}</span>
          ))}
        </div>
      </div>
    </section>
  );
}

function NextUp({ card, now }: { card: Card; now: Date }) {
  const figures = decisionFigures(card, now);
  return (
    <Panel style={{ gridColumn: "span 5", display: "flex", flexDirection: "column", justifyContent: "space-between", padding: "24px 28px", gap: 16 }} aria-label="Next up">
      <div className="qx-row qx-between">
        <Situation kind="you">Newest · {card.action_label}</Situation>
        <Id>{card.case_id}</Id>
      </div>
      <div className="qx-col" style={{ gap: 6 }}>
        <h2 className="qx-h2" style={{ fontSize: 26, lineHeight: "32px" }}>
          <CaseTitle card={card} />
        </h2>
        <p className="qx-meta" style={{ margin: 0, fontSize: 13 }}>{card.status}</p>
      </div>
      <div className="qx-row" style={{ gap: 32, flexWrap: "wrap" }}>
        {figures?.map((fig) => (
          <div key={fig.label} className="qx-col" style={{ gap: 0 }}>
            {fig.flag ? <Flag>{fig.value}</Flag> : <Figure>{fig.value}</Figure>}
            <span className="qx-meta">{fig.label}</span>
          </div>
        ))}
        <div className="qx-grow" />
        <LinkButton variant="ink" href={caseHref(card.case_id)} trailingIcon="arrow-right">
          {card.action ? decisionButton(card.action) : "Open"}
        </LinkButton>
      </div>
    </Panel>
  );
}

function NothingWaiting() {
  return (
    <section style={{ ...sectionStyle, gridColumn: "span 9", justifyContent: "center", gap: 20 }}>
      <AgentField state="done" size="l" />
      <h1 style={{ margin: 0, font: "400 64px/68px var(--font-serif)", letterSpacing: "-0.015em" }}>
        Nothing waiting for you. <em>The agent is on it.</em>
      </h1>
    </section>
  );
}

function Working({ view, now }: { view: HomeView; now: Date }) {
  const { suppliers, cases, nextDeadline } = view.waitingSuppliers;
  const busy = view.working.length > 0;
  return (
    <section style={{ ...sectionStyle, gridColumn: "span 3" }} aria-label="QUOMP is working">
      <div className="qx-row qx-between">
        <h2 className="qx-label" style={{ margin: 0 }}>{busy ? "QUOMP is working" : "QUOMP"}</h2>
        <span className="qx-meta">live</span>
      </div>
      <div style={{ margin: "6px 0" }}>
        <AgentField state={busy ? "work" : cases ? "wait" : "done"} size="l" />
      </div>
      {busy ? (
        <ul className="qx-list" style={{ gap: 10, fontSize: 13, lineHeight: "18px" }}>
          {view.working.map((w) => (
            <li key={w.key} className="qx-row qx-between" style={{ alignItems: "baseline" }}>
              <span style={{ minWidth: 0 }}>
                <b style={{ fontWeight: 500 }}>{w.title}</b>
                <span className="qx-meta" style={{ display: "block" }}>
                  {w.detail}
                  {w.caseId && (
                    <>
                      {" · "}
                      <Id>{w.caseId}</Id>
                    </>
                  )}
                </span>
              </span>
              <span className="qx-age">{format.age(w.since, now)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <span className="qx-meta" style={{ fontSize: 13 }}>Nothing running right now.</span>
      )}
      {cases > 0 && (
        <span className="qx-meta" style={{ marginTop: "auto" }}>
          Waiting on {format.plural(suppliers, "supplier")} in {format.plural(cases, "case")}
          {nextDeadline && ` · next deadline ${deadlineWords(nextDeadline, now)}`}
        </span>
      )}
    </section>
  );
}

function Pipeline({ view }: { view: HomeView }) {
  return (
    <section
      style={{ gridColumn: "span 12", display: "grid", gridTemplateColumns: "180px repeat(5, minmax(0, 1fr)) 120px", gap: 20, alignItems: "end", padding: "20px 0", borderTop: "1px solid var(--border)", borderBottom: "1px solid var(--border)" }}
      aria-label="Pipeline"
    >
      <div className="qx-col" style={{ gap: 2 }}>
        <span className="qx-h3">Pipeline</span>
        <span className="qx-meta">{view.open.length} open · by stage</span>
      </div>
      {view.pipeline.map((stage) => (
        <a key={stage.key} href={href.cases(stage.key)} className="qx-col" style={{ gap: 8, textDecoration: "none", minWidth: 0 }} aria-label={`${stage.label}: ${stage.count}`}>
          <div className="qx-row" style={{ gap: 8, alignItems: "baseline" }}>
            <Figure muted={!stage.count}>{stage.count}</Figure>
            <span className="qx-label">{stage.label}</span>
          </div>
          {stage.count ? <PipelineTicks ticks={stage.ticks} /> : <PipelineTicks ticks={[]} />}
        </a>
      ))}
      <a href={href.cases("all")} className="qx-col" style={{ gap: 8, textDecoration: "none", alignItems: "flex-end" }}>
        <div className="qx-row" style={{ gap: 8, alignItems: "baseline" }}>
          <Figure muted>{view.done.length}</Figure>
          <span className="qx-label">Done</span>
        </div>
        <span className="qx-meta" style={{ textDecoration: "underline" }}>View all cases</span>
      </a>
    </section>
  );
}

function Then({ cards, now }: { cards: Card[]; now: Date }) {
  return (
    <section style={{ gridColumn: "span 7", display: "flex", flexDirection: "column", gap: 10, minWidth: 0 }} aria-label="More decisions">
      <div className="qx-row qx-between">
        <h2 className="qx-h3">Then</h2>
        <span className="qx-meta">{cards.length ? `${format.plural(cards.length, "more decision")} · newest first` : "nothing else"}</span>
      </div>
      {cards.length === 0 && <span className="qx-meta" style={{ fontSize: 13 }}>That is the only decision waiting.</span>}
      {cards.map((card) => {
        const fig = rowFigure(card, now);
        return (
          <PanelRow key={card.case_id} href={caseHref(card.case_id)}>
            <span className="qx-grow">
              <b style={{ fontWeight: 500, display: "block" }}>{card.action_label}</b>
              <span className="qx-meta">
                <CaseTitle card={card} /> · <Id>{card.case_id}</Id>
              </span>
            </span>
            {fig && (
              <span style={{ textAlign: "right" }}>
                <b className="qx-num" style={{ fontWeight: 500, display: "block" }}>{fig.value}</b>
                {fig.flag ? <Flag>{fig.note}</Flag> : <span className="qx-meta">{fig.note}</span>}
              </span>
            )}
            <span className="qx-age" style={{ width: 52, textAlign: "right" }}>{format.age(card.updated_at, now)}</span>
          </PanelRow>
        );
      })}
    </section>
  );
}

function WaitingOnOthers({ cards, now }: { cards: Card[]; now: Date }) {
  return (
    <section style={{ gridColumn: "span 7", display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }} aria-label="Waiting on others">
      <div className="qx-row qx-between" style={{ paddingBottom: 8, borderBottom: "1px solid var(--border)" }}>
        <h2 className="qx-h3">Waiting on others</h2>
        <span className="qx-meta">{format.plural(cards.length, "case")}</span>
      </div>
      {cards.length === 0 && <span className="qx-meta" style={{ fontSize: 13, paddingTop: 8 }}>No open case is waiting on anyone.</span>}
      {cards.map((card) => (
        <PanelRow key={card.case_id} variant="open" href={caseHref(card.case_id)}>
          <span className="qx-grow">
            <b style={{ fontWeight: 500, display: "block" }}>{card.status}</b>
            <span className="qx-meta">
              <CaseTitle card={card} /> · <Id>{card.case_id}</Id>
            </span>
          </span>
          <span className="qx-age">{format.age(card.updated_at, now)}</span>
        </PanelRow>
      ))}
    </section>
  );
}

function ToCheck({ cards, now }: { cards: Card[]; now: Date }) {
  return (
    <section style={{ gridColumn: "span 5", display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }} aria-label="To check">
      <div className="qx-row qx-between" style={{ paddingBottom: 8, borderBottom: "1px solid var(--border)" }}>
        <h2 className="qx-h3">To check</h2>
        <span className="qx-meta">{cards.length ? `${format.plural(cards.length, "case")} · stuck or a follow-up` : "nothing"}</span>
      </div>
      {cards.length === 0 && <span className="qx-meta" style={{ fontSize: 13, paddingTop: 8 }}>No case is stuck.</span>}
      {cards.map((card) => (
        <PanelRow key={card.case_id} variant="open" href={caseHref(card.case_id)}>
          <span className="qx-grow">
            <Flag>{situation(card).word}</Flag>
            <b style={{ fontWeight: 500, display: "block", marginTop: 2 }}>{card.status}</b>
            <span className="qx-meta">
              <CaseTitle card={card} /> · <Id>{card.case_id}</Id>
            </span>
          </span>
          <span className="qx-age">{format.age(card.updated_at, now)}</span>
        </PanelRow>
      ))}
    </section>
  );
}

/** HOME-03: no cases yet. How to start. */
function FirstUse({ address, onNewRequest }: { address: string; onNewRequest: () => void }) {
  return (
    <div className="qx-scroll" style={{ padding: "28px 80px", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 80, alignItems: "center" }}>
      <div className="qx-col" style={{ gap: 24 }}>
        <AgentField state="wait" size="l" />
        <h1 style={{ margin: 0, font: "400 64px/68px var(--font-serif)", letterSpacing: "-0.015em" }}>
          No cases yet. <em>Send the first request.</em>
        </h1>
        <p className="qx-lede" style={{ maxWidth: 520 }}>
          Forward a purchase request to the agent address, or hand one over here. The agent reads it and drafts the RFQ for your approval.
        </p>
      </div>
      <div className="qx-col" style={{ gap: 16 }}>
        <Panel className="qx-col" style={{ gap: 12, padding: 28 }}>
          <span className="qx-label">1 · Forward a request to the agent address</span>
          <span style={{ font: "500 26px/32px var(--font-mono)", letterSpacing: "-0.02em", overflowWrap: "anywhere" }}>{address}</span>
          <CopyAddress address={address} />
        </Panel>
        <Panel className="qx-col" style={{ gap: 12, padding: 28 }}>
          <span className="qx-label">2 · Or give it a file or pasted text</span>
          <Button variant="ink" icon="plus" style={{ alignSelf: "flex-start" }} onClick={onNewRequest}>
            New request
          </Button>
        </Panel>
      </div>
    </div>
  );
}

function CopyAddress({ address }: { address: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      icon={copied ? "check" : "copy"}
      style={{ alignSelf: "flex-start" }}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(address);
          setCopied(true);
          setTimeout(() => setCopied(false), 2500);
        } catch {
          setCopied(false); // the address stays visible to copy by hand
        }
      }}
    >
      {copied ? "Copied" : "Copy the address"}
    </Button>
  );
}
