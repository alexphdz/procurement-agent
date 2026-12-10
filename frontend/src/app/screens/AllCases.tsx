import { useState } from "react";
import { Icon, Id, PanelRow, Seg, Situation, Tabs, format } from "../../design-system";
import type { Board, Card, Column } from "../api";
import { caseHref, filterCases, situation, STAGES } from "../cases";
import { href } from "../route";
import { CaseTitle } from "./Home";

interface AllCasesProps {
  board: Board;
  stage: Column | "all";
  justChanged: Set<string>;
  now?: Date;
}

/** Every case, with stage tabs and a search (§8.2, HOME-05). */
export function AllCases({ board, stage, justChanged, now = new Date() }: AllCasesProps) {
  const [query, setQuery] = useState("");
  const cards = filterCases(board.cards, stage, query);
  const count = (key: Column) => board.cards.filter((c) => c.column === key).length;
  return (
    <div style={{ flex: 1, minHeight: 0, padding: "28px 40px", display: "flex", flexDirection: "column", gap: 24 }}>
      <div className="qx-row qx-between" style={{ flexWrap: "wrap", gap: 16 }}>
        <Tabs
          label="Stage"
          value={stage}
          onChange={(key) => (location.hash = href.cases(key))}
          items={[{ key: "all" as const, label: "All", count: board.cards.length }, ...STAGES.map((s) => ({ key: s.key, label: s.label, count: count(s.key) }))]}
        />
        <label className="qx-row" style={{ gap: 8, height: 40, width: 300, padding: "0 14px", borderRadius: 999, background: "var(--surface-raised)", border: "1px solid var(--border-strong)", color: "var(--muted)" }}>
          <Icon name="search" size="s" />
          <input
            type="search"
            aria-label="Search cases"
            placeholder="Search by item, ID or status"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ border: 0, outline: 0, background: "transparent", font: "400 14px/20px var(--font-sans)", width: "100%", color: "var(--ink)" }}
          />
        </label>
      </div>
      <div className="qx-col" style={{ gap: 8, flex: 1, minHeight: 0, overflow: "auto" }}>
        {cards.length === 0 && (
          <p className="qx-meta" style={{ fontSize: 13 }}>{query ? `No case matches “${query}”.` : "No cases in this stage."}</p>
        )}
        {cards.map((card) => (
          <CaseRow key={card.case_id} card={card} changed={justChanged.has(card.case_id)} now={now} />
        ))}
      </div>
    </div>
  );
}

/** One case in a list (CARD-01…10). */
export function CaseRow({ card, changed, now }: { card: Card; changed: boolean; now: Date }) {
  const sit = situation(card);
  const q = card.quotes;
  return (
    <PanelRow href={caseHref(card.case_id)} style={changed ? { borderColor: "var(--ink)", boxShadow: "0 0 0 1px var(--ink)" } : undefined}>
      <span style={{ width: 190, flex: "none" }}>
        <Situation kind={sit.kind}>{sit.word}</Situation>
      </span>
      <span className="qx-grow">
        <b style={{ fontWeight: 500, display: "block" }}>
          <CaseTitle card={card} />
        </b>
        <span className="qx-meta" style={{ fontSize: 13 }}>{card.status}</span>
      </span>
      {card.column === "quotes" && q && (
        <span className="qx-col" style={{ gap: 4, alignItems: "flex-end", flex: "none" }}>
          <span className="qx-row" style={{ gap: 8 }}>
            <span style={{ width: 64 }}>
              <Seg parts={Array.from({ length: q.invited }, (_, i) => ({ kind: i < q.received ? ("on" as const) : ("rest" as const) }))} />
            </span>
            <b className="qx-num" style={{ fontWeight: 500 }}>
              {q.received} of {q.invited}
            </b>
          </span>
          {card.deadline && <span className="qx-meta">{format.deadline(card.deadline, now)}</span>}
        </span>
      )}
      {card.follow_ups_to_review > 0 && sit.kind !== "check" && (
        <span className="qx-flag" style={{ flex: "none" }}>{format.plural(card.follow_ups_to_review, "follow-up")} to review</span>
      )}
      {card.security_flags > 0 && (
        <span style={{ flex: "none", fontSize: 12 }}>
          <Situation kind="bad">Suspicious content in the request</Situation>
        </span>
      )}
      {changed && <span className="qx-meta" style={{ flex: "none", color: "var(--ink)" }}>Just changed</span>}
      <span style={{ minWidth: 84, flex: "none", whiteSpace: "nowrap" }}>
        <Id>{card.case_id}</Id>
      </span>
      <span className="qx-age" style={{ width: 52, flex: "none", textAlign: "right" }}>{format.age(card.updated_at, now)}</span>
    </PanelRow>
  );
}
