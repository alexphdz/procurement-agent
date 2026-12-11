// The buyer API (src/procurement_agent/web/api.py, auth_api.py) as the official UI reads it.

export type Column = "request" | "rfq" | "quotes" | "comparison" | "po" | "done";
export type Action = "approve_rfq" | "choose_supplier" | "approve_po" | "send_questions";

export interface Figures {
  // send_questions
  missing?: number;
  items?: number;
  // approve_rfq
  suppliers?: number;
  answer_by?: string;
  // choose_supplier
  best_supplier?: string | null;
  best_total?: number | null;
  comparable?: number;
  // approve_po
  supplier?: string;
  total?: number;
  warnings?: number;
  // money
  currency?: string | null;
}

export interface Card {
  case_id: string;
  title: string;
  title_main: string;
  more_items: number;
  requester: string;
  column: Column;
  state: string;
  status: string;
  attention: boolean;
  follow_ups_to_review: number;
  action: Action | null;
  action_label: string | null;
  busy: boolean;
  busy_label: string | null;
  quotes: { received: number; invited: number } | null;
  security_flags: number;
  created_at: string;
  updated_at: string;
  deadline: string | null;
  figures: Figures;
}

export interface ActivityEvent {
  at: string;
  case_id: string;
  actor: string;
  text: string;
  detail: string;
  problem: boolean;
  who: "agent" | "member" | "supplier" | "requester";
  decision: boolean;
}

export interface Board {
  columns: Array<{ key: Column; label: string }>;
  cards: Card[];
  needs_you: Card[];
  incoming: Array<{ id: string; label: string; started_at: string }>;
  activity: ActivityEvent[];
  mode: "simulated" | "mailgun";
  buyer: string;
  buyer_address: string;
  ai_cost_today: number;
}

export interface Me {
  auth: boolean;
  name: string;
  email?: string;
  role?: "admin" | "buyer";
  company: string;
  organization_id?: string;
  companies?: Array<{ id: string; name: string }>;
}

export interface JobStatus {
  running: boolean;
  label?: string;
  result?: {
    case_id?: string;
    created?: boolean;
    error?: string;
    follow_up?: { kind: string; status: string; summary: string; case_state: string } | null;
  } | null;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Fired when the server says the session is over (401 outside /api/auth). */
export const SESSION_ENDED = "procure:session-ended";

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, { credentials: "same-origin", ...init });
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && !path.startsWith("/api/auth/")) {
    window.dispatchEvent(new Event(SESSION_ENDED));
  }
  if (!response.ok) throw new ApiError(response.status, body.detail || `Error ${response.status}`);
  return body as T;
}

export const post = <T>(path: string, data?: unknown) =>
  api<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data ?? {}) });

export const getBoard = () => api<Board>("/api/board");
export const getMe = () => api<Me>("/api/auth/me");
export const requestLink = (email: string) => post<{ status: string }>("/api/auth/request-link", { email });
export const logout = () => post<{ status: string }>("/api/auth/logout");
export const switchCompany = (organization_id: string) => post<{ status: string }>("/api/auth/switch", { organization_id });
export const getJob = (id: string) => api<JobStatus>(`/api/jobs/${encodeURIComponent(id)}`);

export function sendRequest(input: { text: string; file: File | null; approvedBy?: string }) {
  const data = new FormData();
  if (input.approvedBy) data.append("approved_by", input.approvedBy);
  if (input.file) data.append("file", input.file);
  else data.append("text", input.text);
  return api<{ job_id: string }>("/api/requests", { method: "POST", body: data });
}
