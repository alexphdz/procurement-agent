// The case's human gates (web/api.py). Every one of these is a buyer decision or action.
import { api, post } from "../api";
import type { CaseDetail } from "./types";

const base = (id: string) => `/api/cases/${encodeURIComponent(id)}`;

export const getCase = (id: string) => api<CaseDetail>(base(id));

export const fileHref = (id: string, name: string) => `${base(id)}/files/${encodeURIComponent(name)}`;
export const poDraftHref = (id: string, format: string) => `${base(id)}/po-draft?format=${encodeURIComponent(format)}`;

export const approveRfq = (id: string) => post(`${base(id)}/approve-rfq`);
export const requestRfqChanges = (id: string, comment: string) => post(`${base(id)}/request-rfq-changes`, { comment });
export const rejectRfq = (id: string, reason: string | null) => post(`${base(id)}/reject-rfq`, { reason });
export const sendQuestions = (id: string, to: string | null) => post(`${base(id)}/send-questions`, { to });
export const choose = (id: string, supplier_id: string, reason: string | null) => post(`${base(id)}/choose`, { supplier_id, reason });
export const approvePo = (id: string) => post(`${base(id)}/approve-po`);
export const requestPoChanges = (id: string, comment: string) => post(`${base(id)}/request-po-changes`, { comment });
export const rejectPo = (id: string, reason: string | null) => post(`${base(id)}/reject-po`, { reason });
export const chooseAnother = (id: string) => post(`${base(id)}/choose-another-supplier`);
export const closeReception = (id: string) => post(`${base(id)}/close-reception`);

export function addQuote(id: string, input: { supplierId: string; text: string; file: File | null }) {
  const data = new FormData();
  data.append("supplier_id", input.supplierId);
  data.append("text", input.text);
  if (input.file) data.append("file", input.file);
  return api(`${base(id)}/quotes`, { method: "POST", body: data });
}

export interface Candidates {
  allowed: boolean;
  suppliers: Array<{ id: string; name: string; city: string; country: string; lead_time_days: number; added_by_buyer: boolean }>;
  categories: string[];
}
export const getCandidates = (id: string) => api<Candidates>(`${base(id)}/candidates`);

export interface NewSupplier {
  name: string;
  email: string;
  city: string;
  country: string;
  category: string;
}
export const invite = (id: string, supplier_ids: string[], new_suppliers: NewSupplier[]) =>
  post<{ supplier_ids: string[] }>(`${base(id)}/invite`, { supplier_ids, new_suppliers });

export interface Correction {
  items: Array<{ item: number; quantity: string | null; unit: string | null; specifications: string | null }>;
  required_by: string | null;
  delivery_site: string | null;
  requisition_approval: string | null;
  approval_note: string | null;
  resolved_gaps: string[];
}
export const correct = (id: string, body: Correction) => post(`${base(id)}/correct`, body);

export function correctDocument(id: string, input: { text: string; file: File | null }) {
  const data = new FormData();
  if (input.file) data.append("file", input.file);
  else data.append("text", input.text);
  return api(`${base(id)}/correct-document`, { method: "POST", body: data });
}
