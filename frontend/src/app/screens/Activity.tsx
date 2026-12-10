import { useState } from "react";
import { Drawer, Tabs, format } from "../../design-system";
import type { ActivityEvent, Board } from "../api";
import { caseHref } from "../cases";

type Filter = "all" | "problems" | "decisions";

const WHO: Record<ActivityEvent["who"], string> = { agent: "Agent", supplier: "Supplier", requester: "Requester", member: "" };

/** Problem events in the last day: the count on the Activity button. */
export function problemCount(board: Board, now: Date = new Date()): number {
  return board.activity.filter((e) => e.problem && now.getTime() - new Date(e.at).getTime() < 86400000).length;
}

function dayLabel(at: string, now: Date): string {
  const date = new Date(at);
  const days = Math.round((new Date(now.toDateString()).getTime() - new Date(date.toDateString()).getTime()) / 86400000);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : format.day(date, now);
}

const mark = (e: ActivityEvent) => (e.problem ? "bad" : e.decision ? "you" : e.who === "supplier" || e.who === "requester" ? "hollow" : undefined);
const isCase = (id: string) => id && id !== "system" && id !== "UNMATCHED";

/** The last 40 events of the company (§8.3, HOME-06). */
export function Activity({ board, company, onClose, now = new Date() }: { board: Board; company: string; onClose: () => void; now?: Date }) {
  const [filter, setFilter] = useState<Filter>("all");
  const all = board.activity;
  const events = all.filter((e) => filter === "all" || (filter === "problems" ? e.problem : e.decision));
  const groups: Array<{ label: string; events: ActivityEvent[] }> = [];
  for (const e of events) {
    const label = dayLabel(e.at, now);
    if (groups.at(-1)?.label !== label) groups.push({ label, events: [] });
    groups.at(-1)!.events.push(e);
  }
  const problems = all.filter((e) => e.problem).length;
  return (
    <Drawer
      label="Activity"
      title="Activity"
      subtitle={`Last ${all.length} events in ${company}`}
      onClose={onClose}
      width={520}
      toolbar={
        <div style={{ alignSelf: "flex-start" }}>
          <Tabs
            label="Show"
            value={filter}
            onChange={setFilter}
            items={[
              { key: "all", label: "All", count: all.length },
              { key: "problems", label: "Problems", count: problems },
              { key: "decisions", label: "Decisions", count: all.filter((e) => e.decision).length },
            ]}
          />
        </div>
      }
    >
      {events.length === 0 && <p className="qx-meta" style={{ fontSize: 13 }}>{filter === "all" ? "Nothing yet." : `No ${filter} in the last ${all.length} events.`}</p>}
      {groups.map((group) => (
        <div key={group.label} className="qx-col" style={{ gap: 12 }}>
          <span className="qx-label">{group.label}</span>
          <ul className="qx-tl">
            {group.events.map((e, i) => {
              const fresh = now.getTime() - new Date(e.at).getTime() < 120000;
              return (
                <li
                  key={`${e.at}-${e.case_id}-${i}`}
                  style={fresh ? { background: "var(--processing-subtle)", margin: "-8px -12px 10px", padding: "8px 12px 10px", borderRadius: 12 } : undefined}
                >
                  <span className="qx-age">{format.time(e.at)}</span>
                  <em className={mark(e)} aria-hidden="true" />
                  <div>
                    <b style={{ fontWeight: 500, color: e.problem ? "var(--error)" : undefined }}>{e.text}</b>
                    {e.detail && <div className="qx-meta">{e.detail}</div>}
                    <div className="qx-meta">
                      {isCase(e.case_id) && (
                        <>
                          <a className="qx-id qx-id--ink" href={caseHref(e.case_id)}>{e.case_id}</a>
                          {" · "}
                        </>
                      )}
                      {WHO[e.who] || e.actor} · {format.relative(e.at, now)}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </Drawer>
  );
}
