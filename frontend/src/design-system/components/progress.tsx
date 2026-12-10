import { cx } from "../cx";

/** A step as the API reports it (views.steps): done / current / working / pending / stopped. */
export type StepStatus = "done" | "current" | "working" | "pending" | "stopped";

export interface Step {
  label: string;
  status: StepStatus;
}

/** Steps 3, 7 and 9 (Your approval, Your choice, Your approval) are the buyer's. */
export const BUYER_STEPS = new Set([2, 6, 8]);

/** The design system class of one segment (ProgressSteps guidelines). */
export function stepClass(status: StepStatus, buyer: boolean): string {
  const base = (() => {
    switch (status) {
      case "done":
        return "on";
      case "working":
        return "work";
      case "stopped":
        return "stop";
      case "current":
        return buyer ? "now" : "cur"; // the buyer's turn is terracotta; waiting on others is outlined
      default:
        return "";
    }
  })();
  return cx(buyer && "b", base);
}

interface ProgressStepsProps {
  steps: Step[];
  /** Width of the bar; the bar is fluid by default. */
  width?: number | string;
}

/** Ten square segments of equal height; the buyer's steps differ by form, not size. */
export function ProgressSteps({ steps, width }: ProgressStepsProps) {
  const index = steps.findIndex((s) => s.status !== "done");
  const current = index === -1 ? steps.length - 1 : index;
  const summary = `Step ${current + 1} of ${steps.length} · ${steps[current]?.label ?? ""}`;
  return (
    <div className="qx-steps" style={{ width }} role="img" aria-label={summary}>
      {steps.map((step, i) => (
        <i key={i} className={stepClass(step.status, BUYER_STEPS.has(i)) || undefined} />
      ))}
    </div>
  );
}

/** "Step 3 of 10 · Your approval", from the same steps. */
export function stepSummary(steps: Step[]): { number: number; total: number; label: string } {
  const index = steps.findIndex((s) => s.status !== "done");
  const current = index === -1 ? steps.length - 1 : index;
  return { number: current + 1, total: steps.length, label: steps[current]?.label ?? "" };
}

/** The ten labels under the bar, when there is room; the current one in ink. */
export function StepLabels({ steps }: { steps: Step[] }) {
  return (
    <div className="qx-stepsl" aria-hidden="true">
      {steps.map((step, i) =>
        step.status === "current" || step.status === "working" || step.status === "stopped" ? (
          <b key={i}>{step.label}</b>
        ) : (
          <span key={i}>{step.label}</span>
        ),
      )}
    </div>
  );
}
