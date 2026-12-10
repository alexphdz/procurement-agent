import { useState } from "react";
import { AgentField, Icon, Pill, ToastProvider } from "../design-system";
import { Catalog } from "../catalog/Catalog";
import { CaseScreen } from "./case/CaseScreen";
import { Frame } from "./Frame";
import { useRoute, type Route } from "./route";
import { Activity, problemCount } from "./screens/Activity";
import { AllCases } from "./screens/AllCases";
import { Home } from "./screens/Home";
import { FollowUpOutcome, NewRequestDialog, useRequestOutcome } from "./screens/NewRequest";
import { SignIn } from "./screens/SignIn";
import { BoardProvider, SessionProvider, useBoard, useMe, useSession } from "./session";

/** The official buyer UI. */
export function App() {
  return (
    <ToastProvider>
      <SessionProvider>
        <Gate />
      </SessionProvider>
    </ToastProvider>
  );
}

function Gate() {
  const route = useRoute();
  const { state } = useSession();
  if (route.page === "design-system") return <Catalog />;
  if (state.status === "loading") return <Loading />;
  if (state.status === "out") return <SignIn expired={route.page === "login" && route.expired} ended={state.ended} />;
  if (route.page === "login") {
    location.hash = "#/";
    return <Loading />;
  }
  return (
    <BoardProvider>
      <SignedIn route={route} />
    </BoardProvider>
  );
}

function Loading() {
  return (
    <div className="qx qx-app" style={{ display: "grid", placeItems: "center" }} role="status" aria-label="Loading">
      <AgentField state="work" size="l" />
    </div>
  );
}

function SignedIn({ route }: { route: Exclude<Route, { page: "login" | "design-system" }> }) {
  const me = useMe();
  const { board, justChanged } = useBoard();
  const [dialog, setDialog] = useState(false);
  const [activity, setActivity] = useState(false);
  const outcome = useRequestOutcome(() => setDialog(true));
  const problems = board ? problemCount(board) : 0;
  const dialogs = (
    <>
      {dialog && <NewRequestDialog address={board?.buyer_address ?? ""} onClose={() => setDialog(false)} onSent={outcome.follow} />}
      {activity && board && <Activity board={board} company={me.company} onClose={() => setActivity(false)} />}
      {outcome.followUp && <FollowUpOutcome outcome={outcome.followUp} onClose={outcome.closeFollowUp} />}
    </>
  );
  if (route.page === "case") {
    return (
      <>
        <CaseScreen key={route.id} id={route.id} onNewRequest={() => setDialog(true)} />
        {dialogs}
      </>
    );
  }

  const activityButton = (
    <Pill onClick={() => setActivity(true)}>
      <Icon name="bell" size="s" />
      Activity
      {problems > 0 && <span style={{ color: "var(--error)" }}>· {problems} {problems === 1 ? "problem" : "problems"}</span>}
    </Pill>
  );

  const screen = !board ? (
    <div style={{ flex: 1, display: "grid", placeItems: "center" }} role="status" aria-label="Loading">
      <AgentField state="work" size="l" />
    </div>
  ) : route.page === "cases" ? (
    <AllCases board={board} stage={route.stage} justChanged={justChanged} />
  ) : (
    <Home board={board} onNewRequest={() => setDialog(true)} />
  );

  return (
    <>
      <Frame section="cases" title={route.page === "cases" ? "All cases" : "Cases"} actions={activityButton} onNewRequest={() => setDialog(true)}>
        {screen}
      </Frame>
      {dialogs}
    </>
  );
}
