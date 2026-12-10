import { useCallback, useEffect, useRef, useState, type ReactElement } from "react";
import { AgentField, Id, LinkButton, Pill, ProgressSteps, Situation, format, stepSummary, useToast } from "../../design-system";
import { ApiError } from "../api";
import { situation } from "../cases";
import { Frame } from "../Frame";
import { href } from "../route";
import { CaseTitle } from "../screens/Home";
import { CaseRecord } from "./CaseRecord";
import { CaseDialog, type Dialog } from "./dialogs";
import { getCase } from "./api";
import { view, type View } from "./model";
import type { CaseDetail } from "./types";
import { ApprovePo, Choose, Quotes } from "./views/Commercial";
import { ApproveRfq, Questions } from "./views/Decisions";
import { Check, Closed, QuestionsSent, Working, type ViewProps } from "./views/Status";

const POLL_MS = 2000;
const DECISIONS = new Set<View>(["questions", "approveRfq", "choose", "approvePo"]);

function useCaseDetail(id: string) {
  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [missing, setMissing] = useState(false);
  const key = useRef("");
  const load = useCallback(async () => {
    try {
      const next = await getCase(id);
      const k = JSON.stringify(next);
      if (k !== key.current) {
        key.current = k;
        setDetail(next);
      }
      setMissing(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) setMissing(true);
    }
  }, [id]);
  useEffect(() => {
    setDetail(null);
    key.current = "";
    load();
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);
  return { detail, missing, load };
}

const VIEWS: Record<View, (props: ViewProps) => ReactElement | null> = {
  working: Working,
  questions: Questions,
  questionsSent: QuestionsSent,
  approveRfq: ApproveRfq,
  quotes: Quotes,
  choose: Choose,
  approvePo: ApprovePo,
  check: Check,
  closed: Closed,
};

/** The case (§6): identity, progress, what is needed now, secondary actions, reference on demand. */
export function CaseScreen({ id, onNewRequest }: { id: string; onNewRequest: () => void }) {
  const { detail, missing, load } = useCaseDetail(id);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [record, setRecord] = useState(false);
  const toast = useToast();
  const ownAction = useRef(0);
  const previous = useRef<View | null>(null);
  const now = new Date();

  const afterAction = useCallback(() => {
    ownAction.current = Date.now();
    load();
  }, [load]);

  const current = detail ? view(detail) : null;

  // Someone else decided while the buyer was looking: the decision disappears and we say why (CASEX-15).
  useEffect(() => {
    if (!detail || !current) return;
    const before = previous.current;
    previous.current = current;
    if (before && before !== current && DECISIONS.has(before) && Date.now() - ownAction.current > 10000) {
      const last = [...detail.timeline].reverse().find((e) => e.decision);
      toast.show(
        last ? `${last.text} by ${last.actor} at ${format.time(last.at)}. This screen shows the case as it is now.` : "The case changed while you were looking. This screen shows it as it is now.",
        { sticky: true },
      );
      setDialog(null);
    }
  }, [detail, current, toast]);

  if (missing) return <NotFound id={id} onNewRequest={onNewRequest} />;
  if (!detail || !current) {
    return (
      <Frame section="cases" title={id} onNewRequest={onNewRequest} back={{ href: href.home, label: "Back to cases" }}>
        <div style={{ flex: 1, display: "grid", placeItems: "center" }} role="status" aria-label="Loading">
          <AgentField state="work" size="l" />
        </div>
      </Frame>
    );
  }

  const card = detail.card;
  const sit = situation(card);
  const steps = stepSummary(detail.steps);
  const Body = VIEWS[current];
  return (
    <>
      <Frame
        section="cases"
        title={<CaseTitle card={card} />}
        subtitle={<Id>{`${card.case_id} · created ${format.day(card.created_at, now)}`}</Id>}
        back={{ href: href.home, label: "Back to cases" }}
        aside={<Situation kind={sit.kind}>{sit.kind === "you" ? "Your turn" : sit.word}</Situation>}
        actions={
          <Pill icon="history" onClick={() => setRecord(true)}>
            Case record
          </Pill>
        }
        onNewRequest={onNewRequest}
      >
        <div className="qx-row" style={{ height: 52, flex: "none", padding: "0 40px", gap: 20, borderBottom: "1px solid var(--border)" }}>
          <ProgressSteps steps={detail.steps} width={300} />
          <span style={{ fontWeight: 500, whiteSpace: "nowrap" }}>
            Step {steps.number} of {steps.total} · {steps.label}
          </span>
          <span className="qx-meta" style={{ fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{card.status}</span>
        </div>
        <Body detail={detail} now={now} refresh={afterAction} open={setDialog} openRecord={() => setRecord(true)} />
      </Frame>
      {dialog && !card.busy && <CaseDialog dialog={dialog} detail={detail} onClose={() => setDialog(null)} refresh={afterAction} />}
      {record && <CaseRecord detail={detail} onClose={() => setRecord(false)} now={now} />}
    </>
  );
}

/** CASEX-16: wrong link, or a case of another company. */
function NotFound({ id, onNewRequest }: { id: string; onNewRequest: () => void }) {
  return (
    <Frame section="cases" title="Case not found" onNewRequest={onNewRequest} back={{ href: href.home, label: "Back to cases" }}>
      <div className="qx-scroll" style={{ padding: "80px 40px" }}>
        <div className="qx-col" style={{ gap: 20, maxWidth: 640 }}>
          <AgentField state="fail" size="l" />
          <Id>{id}</Id>
          <h1 style={{ margin: 0, font: "400 56px/60px var(--font-serif)", letterSpacing: "-0.015em" }}>
            This case <em>isn’t here.</em>
          </h1>
          <p className="qx-lede">The link may be wrong, or the case belongs to another company. If you work for more than one, switch company from your menu.</p>
          <LinkButton variant="ink" href={href.home} style={{ alignSelf: "flex-start" }}>
            Back to cases
          </LinkButton>
        </div>
      </div>
    </Frame>
  );
}
