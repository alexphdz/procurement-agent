import type { CSSProperties } from "react";
import { cx } from "../cx";

/** What the agent is doing, as the design system's field of 32 dots. */
export type AgentState = "work" | "wait" | "you" | "done" | "fail";

// The exact patterns of the design system (AgentField preview), row by row, 8 dots per row:
// "." faint, "m" mid, "s" solid, "y" the terracotta square (waits on you), "x" the failure diamond.
export const AGENT_PATTERNS: Record<AgentState, string> = {
  work: "..s..m...m.s..m.s..m.s...s..m..s",
  wait: "ss..m...ss.m....ss....m.ss..m...",
  you: "ssss.m..ssss..m.ssssy...ssss.m..",
  done: "ssssssssssssssssssssssssssssssss",
  fail: "ss..m...ss.x....ss......ss..m...",
};

const MOTION: Partial<Record<AgentState, string>> = {
  work: "qx-field--work",
  wait: "qx-field--wait",
  you: "qx-field--wait",
};

interface AgentFieldProps {
  state: AgentState;
  /** "m" = 6px dots (default), "l" = 10px, or a dot size in px for a brand moment (sign-in: 28). */
  size?: "m" | "l" | number;
}

/**
 * The agent's presence. Always placed beside a sentence that says what is happening (that
 * sentence is the accessible text; the field itself is decorative). Never on a dark plate.
 */
export function AgentField({ state, size = "m" }: AgentFieldProps) {
  return (
    <div
      className={cx("qx-field", MOTION[state], size !== "m" && "qx-field--l")}
      style={typeof size === "number" ? ({ "--g": `${size}px`, "--gap": `${Math.round(size * 0.8)}px` } as CSSProperties) : undefined}
      aria-hidden="true"
      data-state={state}
    >
      {[...AGENT_PATTERNS[state]].map((dot, i) => (
        <i key={i} className={dot === "." ? undefined : dot} />
      ))}
    </div>
  );
}
