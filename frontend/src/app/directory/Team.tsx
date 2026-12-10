import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AgentField, Button, Card as Panel, Id, Select, Situation, Table, TextInput, useToast } from "../../design-system";
import * as api from "./api";
import type { TeamMember } from "./api";

type Role = "admin" | "buyer";
const ROLES = [
  { value: "buyer", label: "Buyer" },
  { value: "admin", label: "Admin" },
];

/** Who uses the agent in this company (§12, TEAM-01…06). Actions for admins only. */
export function Team() {
  const [team, setTeam] = useState<{ is_admin: boolean; me: string; members: TeamMember[] } | null>(null);
  const [rowError, setRowError] = useState<{ id: string; text: string } | null>(null);
  const toast = useToast();
  const load = useCallback(() => {
    api.getTeam().then(setTeam).catch((e) => toast.show(e.message, { kind: "err" }));
  }, [toast]);
  useEffect(load, [load]);

  const change = async (member: TeamMember, body: { role?: Role; active?: boolean }) => {
    setRowError(null);
    try {
      await api.changeMember(member.id, body);
      toast.show("Saved");
    } catch (e) {
      setRowError({ id: member.id, text: e instanceof Error ? e.message : "Could not save." });
    }
    load();
  };

  if (!team) {
    return (
      <div style={{ flex: 1, display: "grid", placeItems: "center" }} role="status" aria-label="Loading">
        <AgentField state="work" size="l" />
      </div>
    );
  }
  const admin = team.is_admin;
  return (
    <div className="qx-scroll" style={{ padding: "28px 40px" }}>
      <div className="qx-col" style={{ gap: 24, maxWidth: 1040 }}>
        <p className="qx-lede" style={{ margin: 0 }}>
          Everyone here sees the same cases, suppliers and history of the company. Admins can invite people and change roles.
        </p>
        <Table
          caption="Members"
          rows={team.members}
          rowKey={(m) => m.id}
          columns={[
            {
              key: "n",
              header: "Member",
              cell: (m) => (
                <span className="k" style={{ color: m.active ? "var(--ink)" : "var(--muted)", fontWeight: m.active ? 500 : 400 }}>
                  {m.name}
                  {m.id === team.me && <span className="qx-meta"> (you)</span>}
                </span>
              ),
            },
            { key: "e", header: "Email", cell: (m) => <Id ink={m.active}>{m.email}</Id> },
            {
              key: "r",
              header: "Role",
              width: "18%",
              cell: (m) =>
                admin && m.active ? (
                  <div className="qx-col" style={{ gap: 4 }}>
                    <select className="qx-in" aria-label={`Role of ${m.name}`} value={m.role} onChange={(e) => change(m, { role: e.target.value as Role })}>
                      {ROLES.map((r) => (
                        <option key={r.value} value={r.value}>{r.label}</option>
                      ))}
                    </select>
                    {rowError?.id === m.id && <span className="qx-hint qx-hint--err">{rowError.text}</span>}
                  </div>
                ) : (
                  <>
                    {m.role === "admin" ? "Admin" : "Buyer"}
                    {rowError?.id === m.id && <span className="qx-hint qx-hint--err" style={{ display: "block" }}>{rowError.text}</span>}
                  </>
                ),
            },
            { key: "s", header: "Status", cell: (m) => (m.active ? <Situation kind="done">Active</Situation> : <Situation kind="off">Inactive</Situation>) },
            {
              key: "a",
              header: "",
              cell: (m) =>
                admin ? (
                  <button type="button" className="qx-linkish" onClick={() => change(m, { active: !m.active })}>
                    {m.active ? "Deactivate" : "Activate"}
                  </button>
                ) : null,
            },
          ]}
        />
        {admin ? <Invite onInvited={load} /> : <span className="qx-meta">Only admins can invite people and change roles.</span>}
      </div>
    </div>
  );
}

function Invite({ onInvited }: { onInvited: () => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("buyer");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const toast = useToast();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError("Name and a valid email are needed");
      return;
    }
    setSending(true);
    setError(null);
    try {
      await api.inviteMember({ name: name.trim(), email: email.trim(), role });
      toast.show(`Invitation sent to ${email.trim()}`);
      setName("");
      setEmail("");
      setRole("buyer");
      onInvited();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not invite.");
    } finally {
      setSending(false);
    }
  };
  return (
    <Panel className="qx-col" style={{ gap: 16 }}>
      <div className="qx-col" style={{ gap: 2 }}>
        <h2 className="qx-h3">Invite someone</h2>
        <span className="qx-meta">They get an email with a sign-in link: 15 minutes, single use.</span>
      </div>
      <form style={{ display: "grid", gridTemplateColumns: "1fr 1.4fr 160px auto", gap: 12, alignItems: "end" }} onSubmit={submit}>
        <TextInput label="Name" placeholder="Full name" value={name} onChange={(e) => setName(e.target.value)} />
        <TextInput label="Email" placeholder="name@company.com" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={error ?? undefined} />
        <Select label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)} options={ROLES} />
        <Button variant="ink" type="submit" busy={sending} style={{ marginBottom: error ? 22 : 0 }}>
          Send the invitation
        </Button>
      </form>
    </Panel>
  );
}
