// Suppliers (Phase 19), purchase history (Phase 20) and team (V1-04) endpoints.
import { api, post } from "../api";

export interface Supplier {
  id: string;
  name: string;
  email: string;
  country: string;
  city: string;
  categories: string[];
  lead_time_days: number;
  currency: string;
  active: boolean;
}

export const getSuppliers = () => api<{ suppliers: Supplier[]; categories: string[] }>("/api/suppliers");
export const templateHref = "/api/suppliers/template.csv";

export const patchSupplier = (id: string, body: Partial<Pick<Supplier, "email" | "categories" | "lead_time_days" | "active">>) =>
  api<Supplier>(`/api/suppliers/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export interface SupplierImportRow {
  row: number;
  action: "add" | "update" | "unchanged" | "reject";
  input: Record<string, string>;
  supplier?: Supplier;
  changes?: Record<string, [unknown, unknown]>;
  reason?: string;
  note?: string;
}

export interface SupplierImport {
  token: string;
  summary: { add: number; update: number; unchanged: number; reject: number };
  rows: SupplierImportRow[];
}

function upload<T>(path: string, file: File) {
  const data = new FormData();
  data.append("file", file);
  return api<T>(path, { method: "POST", body: data });
}

export const previewSuppliers = (file: File) => upload<SupplierImport>("/api/suppliers/import/preview", file);
export const applySuppliers = (token: string) => post<{ added: number; updated: number }>("/api/suppliers/import/apply", { token });

// ---- Purchase history -------------------------------------------------------------------------

export const getHistoryStats = () => api<{ by_source: Record<string, number> }>("/api/memory/stats");

export interface HistoryMatch {
  date: string;
  description: string;
  specifications: string;
  supplier: string;
  unit_price: number;
  currency: string;
  unit: string;
  source: string;
  bought: boolean;
  case_id: string | null;
  similarity: number;
  comparable?: boolean;
}

export interface HistoryResult {
  unit: string | null;
  currency: string | null;
  stats: { n: number; median?: number; min?: number; max?: number; last?: { unit_price: number; date: string; supplier: string } };
  matches: HistoryMatch[];
  not_comparable: number;
}

export const searchHistory = (q: string, unit: string, currency: string) =>
  api<HistoryResult>(`/api/memory/search?${new URLSearchParams({ q, unit, currency })}`);

export interface HistoryImport {
  token: string;
  summary: { add: number; reject: number };
  rows: Array<{ row: number; action: "add" | "reject"; reason?: string; record?: { description: string; unit_price: number; currency: string; unit: string; at: string; supplier_name: string } }>;
}

export const previewHistory = (file: File) => upload<HistoryImport>("/api/memory/import/preview", file);
export const applyHistory = (token: string) => post<{ added: number }>("/api/memory/import/apply", { token });
export const loadDemoHistory = () => post<{ added: number }>("/api/memory/demo");

// ---- Team -------------------------------------------------------------------------------------

export interface TeamMember {
  id: string;
  name: string;
  email: string;
  role: "admin" | "buyer";
  active: boolean;
}

export const getTeam = () => api<{ is_admin: boolean; me: string; members: TeamMember[] }>("/api/team");
export const inviteMember = (body: { name: string; email: string; role: "admin" | "buyer" }) => post<TeamMember>("/api/team/invite", body);
export const changeMember = (id: string, body: { role?: "admin" | "buyer"; active?: boolean }) => post<TeamMember>(`/api/team/${encodeURIComponent(id)}`, body);
