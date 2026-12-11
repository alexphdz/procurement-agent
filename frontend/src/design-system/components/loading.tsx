import { useEffect, useRef } from "react";
import "../quomp/bundle.js";
import { cx } from "../cx";

interface Orb {
  setState(state: "thinking" | "idle"): void;
  destroy(): void;
}

declare global {
  interface Window {
    QUOMP?: { orb(el: HTMLElement, opts: { state?: string; size?: number }): Orb };
  }
}

const ORB_SIZES = { xs: 20, s: 32, m: 64, l: 160 } as const;

/**
 * QUOMP thinking (AgentOrb, drawn by quomp/bundle.js): a turning sphere of dots. Never the status
 * of a case (AgentField) nor loading (below); always with a sentence beside it.
 */
export function AgentOrb({ state = "thinking", size = "m" }: { state?: "thinking" | "idle"; size?: keyof typeof ORB_SIZES }) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const el = ref.current;
    // jsdom has no canvas: tests keep the empty span.
    if (!el || !window.QUOMP || /jsdom/i.test(navigator.userAgent)) return;
    const orb = window.QUOMP.orb(el, { state, size: ORB_SIZES[size] });
    return () => {
      orb.destroy();
      el.innerHTML = "";
    };
  }, [state, size]);
  return <span ref={ref} className={cx("qx-orb", size !== "m" && `qx-orb--${size}`)} />;
}

/** A short wait beside a word ("Sending your message"). */
export function Blink() {
  return <span className="qx-blink" aria-hidden="true" />;
}

/** Inside controls: a busy button, an upload. */
export function Dots() {
  return (
    <span className="qx-dots" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
}

/** A region fetching data: a dot travelling a hairline, under its title. */
export function LoadLine({ label }: { label: string }) {
  return <span className="qx-line" role="progressbar" aria-label={label} />;
}

/** Content not there yet: dotted leaders, one per line. */
export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <span className="qx-skel" aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <i key={i} />
      ))}
    </span>
  );
}
