import { useCallback, useState } from "react";
import { Button, DropZone, Id, LinkButton, Modal, Situation, TextArea, TextInput, useToast } from "../../design-system";
import { getJob, sendRequest, type JobStatus } from "../api";
import { caseHref } from "../cases";
import { useBoard } from "../session";
import { CaseTitle } from "./Home";

const ACCEPTED = [".txt", ".eml", ".pdf", ".xlsx", ".json"];
const FORMATS = "TXT, EML, PDF, Excel or JSON";

/** Why a request cannot be sent yet, or null. */
export function requestProblem(file: File | null, text: string): string | null {
  if (file) {
    const ext = `.${file.name.split(".").pop()?.toLowerCase() ?? ""}`;
    return ACCEPTED.includes(ext) ? null : `“${file.name}” is not accepted: use ${FORMATS}.`;
  }
  return text.trim() ? null : "Add a file or paste the request.";
}

interface DialogProps {
  address: string;
  onClose: () => void;
  /** The request was accepted; its outcome arrives later through this job. */
  onSent: (jobId: string) => void;
}

/** A request that did not arrive by email: one file or pasted text (§9, NEW-01…04). */
export function NewRequestDialog({ address, onClose, onSent }: DialogProps) {
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [approvedBy, setApprovedBy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const send = async () => {
    const problem = requestProblem(file, text);
    if (problem) {
      setError(problem);
      return;
    }
    setSending(true);
    setError(null);
    try {
      const { job_id } = await sendRequest({ text, file, approvedBy: approvedBy.trim() });
      onSent(job_id);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The request could not be sent. Try again.");
      setSending(false);
    }
  };

  return (
    <Modal
      title="New request"
      width={640}
      onClose={onClose}
      footer={
        <>
          <Button variant="ink" busy={sending} onClick={send}>
            {sending ? "Giving it to the agent…" : "Give it to the agent"}
          </Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <p className="qx-meta" style={{ margin: 0, fontSize: 13 }}>
        For a request that didn’t arrive by email. Requests sent to <Id ink>{address}</Id> appear by themselves.
      </p>
      <DropZone accept={ACCEPTED.join(",")} formats={FORMATS} file={file} onFile={(f) => { setFile(f); setError(null); }} />
      <div className="qx-row qx-meta" style={{ gap: 12 }}>
        <span style={{ flex: 1, height: 1, background: "var(--border)" }} />
        or
        <span style={{ flex: 1, height: 1, background: "var(--border)" }} />
      </div>
      <TextArea
        label="Paste the request"
        placeholder="Paste the email or the text of the request"
        style={{ minHeight: 120 }}
        value={text}
        disabled={!!file}
        onChange={(e) => {
          setText(e.target.value);
          setError(null);
        }}
        hint={file ? "The file is used; remove it to paste text instead." : undefined}
      />
      <TextInput
        label="Approved by"
        note="Optional"
        placeholder="Name and role, e.g. Laura Méndez, sales manager"
        value={approvedBy}
        onChange={(e) => setApprovedBy(e.target.value)}
        hint="Without it, the agent waits until the request shows who approved the purchase."
      />
      {error && (
        <span role="alert" style={{ whiteSpace: "normal" }}>
          <Situation kind="bad">{error}</Situation>
        </span>
      )}
    </Modal>
  );
}

// ---- The outcome (arrives seconds to a minute later, wherever the buyer is) ----------------------

type Outcome = NonNullable<JobStatus["result"]>;

const KIND: Record<string, string> = { DUPLICATE: "duplicate", CORRECTION: "correction", CANCELLATION: "cancellation" };

const POLL_MS = 2000;
const GIVE_UP_MS = 3 * 60 * 1000;

/** Follows a new request's job and tells the buyer what it turned out to be (NEW-05…07). */
export function useRequestOutcome(reopen: () => void) {
  const toast = useToast();
  const [followUp, setFollowUp] = useState<Outcome | null>(null);

  const follow = useCallback(
    async (jobId: string) => {
      toast.show("Request received: the agent is reading it");
      const started = Date.now();
      while (Date.now() - started < GIVE_UP_MS) {
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
        let job: JobStatus;
        try {
          job = await getJob(jobId);
        } catch {
          return; // the job is gone (server restarted): the board still shows the case
        }
        if (job.running || !job.result) continue;
        const result = job.result;
        if (result.error) {
          toast.show(`The request could not be read: ${result.error}`, { kind: "err", sticky: true, action: { label: "Try again", onClick: reopen } });
        } else if (result.created && result.case_id) {
          toast.show(
            <>
              New case <Id ink>{result.case_id}</Id> created
            </>,
            { sticky: true, action: { label: "Open it", href: caseHref(result.case_id) } },
          );
        } else if (result.follow_up) {
          setFollowUp(result);
        }
        return;
      }
    },
    [toast, reopen],
  );

  return { follow, followUp, closeFollowUp: () => setFollowUp(null) };
}

/** "No new case: this corrects PR-…" (NEW-06). */
export function FollowUpOutcome({ outcome, onClose }: { outcome: Outcome; onClose: () => void }) {
  const { board } = useBoard();
  const id = outcome.case_id ?? "";
  const kind = KIND[outcome.follow_up?.kind ?? ""] ?? (outcome.follow_up?.kind ?? "follow-up").toLowerCase();
  const card = board?.cards.find((c) => c.case_id === id);
  const verb = kind === "duplicate" ? "duplicates" : kind === "cancellation" ? "cancels" : kind === "correction" ? "corrects" : "follows up";
  return (
    <Modal
      title={`No new case: this ${verb} ${id}`}
      width={560}
      onClose={onClose}
      footer={
        <>
          <LinkButton variant="ink" href={caseHref(id)} onClick={onClose}>Go to {id}</LinkButton>
          <Button variant="ghost" onClick={onClose}>Stay here</Button>
        </>
      }
    >
      {card && (
        <div className="qx-quote qx-col" style={{ gap: 4 }}>
          <b style={{ fontWeight: 500 }}>
            <CaseTitle card={card} />
          </b>
          <span className="qx-meta" style={{ fontSize: 13 }}>{card.status}</span>
        </div>
      )}
      <p style={{ margin: 0, color: "var(--graphite)" }}>
        It was recognized as a <b style={{ color: "var(--ink)" }}>{kind}</b>
        {outcome.follow_up?.summary ? `: ${outcome.follow_up.summary}` : "."}{" "}
        {outcome.follow_up?.status === "NEEDS_BUYER"
          ? "It could not be applied by itself, so it’s marked for your review on the case."
          : outcome.follow_up?.status === "APPLIED"
            ? "The case was updated."
            : "Nothing changed on the case."}
      </p>
    </Modal>
  );
}
