import { useState, type FormEvent } from "react";
import { AgentField, Button, Flag, Logo, Situation, TextInput } from "../../design-system";
import { ApiError, requestLink } from "../api";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

interface SignInProps {
  /** The link the person opened had expired or was already used (AUTH-04). */
  expired: boolean;
  /** The session ended while the app was open (AUTH-06). */
  ended: boolean;
}

/** Sign-in with a link sent by email; no passwords, no sign-up (§13, AUTH-01…06). */
export function SignIn({ expired, ended }: SignInProps) {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState<"form" | "sending" | "sent">("form");
  const [answer, setAnswer] = useState("");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!EMAIL.test(email.trim())) {
      setError("Enter a valid email address, like name@company.com.");
      return;
    }
    setError(null);
    setStep("sending");
    try {
      const { status } = await requestLink(email.trim());
      setAnswer(`${status} Check your inbox; the link works once and expires in 15 minutes.`);
      setStep("sent");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn’t reach QUOMP. Check your connection and try again.");
      setStep("form");
    }
  };

  return (
    <div className="qx qx-app" style={{ display: "grid", gridTemplateColumns: "minmax(0, 560px) 1fr", overflow: "auto" }}>
      <main style={{ padding: "56px 72px", display: "flex", flexDirection: "column", gap: 28, justifyContent: "center" }}>
        <div style={{ marginBottom: 24 }}>
          <Logo kind="wordmark" size={108} />
        </div>
        <h1 style={{ margin: 0 }}>
          <span style={{ display: "block", font: "600 56px/58px var(--font-sans)", letterSpacing: "-0.05em" }}>Your AI buyer.</span>
          <span className="qx-serif" style={{ display: "block", fontSize: 56, lineHeight: "60px" }}>Sign in.</span>
        </h1>
        {step === "sent" ? (
          <div className="qx-col" style={{ gap: 16 }}>
            <AgentField state="done" size="l" />
            <p className="qx-lede" role="status">{answer}</p>
            <Button
              variant="ghost"
              style={{ alignSelf: "flex-start", marginLeft: -18 }}
              onClick={() => {
                setStep("form");
                setEmail("");
              }}
            >
              Use another email
            </Button>
          </div>
        ) : (
          <form className="qx-col" style={{ gap: 28 }} onSubmit={submit} noValidate>
            {expired && <Situation kind="bad">That link expired or was already used. Ask for a new one.</Situation>}
            {ended && !expired && <Flag>Your session ended. Sign in again to continue.</Flag>}
            <p className="qx-lede" style={{ fontSize: 15, lineHeight: "22px" }}>
              Type your work email and we’ll send you a link to sign in. No password to remember.
            </p>
            <TextInput
              label="Work email"
              type="email"
              autoComplete="email"
              autoFocus
              placeholder="you@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              error={error ?? undefined}
            />
            <Button variant="ink" type="submit" busy={step === "sending"} style={{ height: 48, padding: "0 24px", alignSelf: "flex-start" }}>
              {step === "sending" ? "Sending…" : "Send me a link"}
            </Button>
          </form>
        )}
      </main>
      <div style={{ display: "grid", placeItems: "center", borderLeft: "1px solid var(--border)" }}>
        <AgentField state={step === "sending" ? "work" : "you"} size={28} />
      </div>
    </div>
  );
}
