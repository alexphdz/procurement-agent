// GET /api/cases/{id} (web/api.py case_detail) as the case screen reads it. Only what is shown.
import type { ActivityEvent, Card } from "../api";
import type { StepStatus } from "../../design-system";

export interface Incoterm {
  rule: string;
  named_place?: string | null;
}

export interface RequestItem {
  description: string;
  quantity: number | null;
  unit: string | null;
  specifications: string | null;
}

export interface PurchaseRequest {
  request_id: string | null;
  requester: string | null;
  department: string | null;
  delivery_site: string | null;
  required_by: string | null;
  cost_center: string | null;
  requisition_approval: string;
  contract_reference: string | null;
  source_format: string;
  items: RequestItem[];
  spec_gaps: string[];
  security_flags: string[];
}

export interface Rfq {
  rfq_id: string;
  supplier_ids: string[];
  items: RequestItem[];
  required_by: string | null;
  delivery_site: string;
  incoterm: Incoterm | string | null;
  currency: string;
  response_deadline: string;
  message_body: string;
}

export interface Approval {
  decision: "APPROVED" | "REJECTED";
  decided_by: string;
  decided_at: string;
  comment: string | null;
}

export interface QuoteIssue {
  flag: string;
  detail: string;
}

export interface QuotedItem {
  rfq_item: number;
  description: string | null;
  unit: string | null;
  unit_raw: string | null;
  price: number | null;
  price_per_quantity: number;
}

export interface Quote {
  quote_id: string;
  supplier_id: string;
  received_at: string;
  status: "VALID" | "EXTRACTION_FAILED" | "DECLINED";
  items: QuotedItem[];
  currency: string | null;
  incoterm: Incoterm | null;
  lead_time_days: number | null;
  valid_until: string | null;
  payment_terms: string | null;
  issues: QuoteIssue[];
  error: string | null;
  notes: string | null;
  source: "EMAIL" | "FORWARDED" | "ENTERED";
  added_by: string | null;
  payload: { from_email: string; subject: string; body: string };
}

export interface ComparisonRow {
  supplier_id: string;
  supplier_name: string;
  comparable: boolean;
  reasons: QuoteIssue[];
  warnings: QuoteIssue[];
  items_subtotal: number | null;
  extra_costs: number;
  total: number | null;
  currency: string | null;
  lead_time_days: number | null;
  on_time: boolean | null;
  score: number | null;
  rank: number | null;
  history: Array<{ item: number; vs_median_pct: number | null; vs_last_pct: number | null }>;
}

export interface HistoryBase {
  item: number;
  n: number;
  unit: string | null;
  currency: string | null;
  median: number | null;
  last_price: number | null;
  last_date: string | null;
  last_supplier: string | null;
}

export interface Comparison {
  status: "DRAFT" | "FINAL";
  currency: string;
  weights: { price: number; lead_time: number };
  rows: ComparisonRow[];
  summary: string;
  history: HistoryBase[];
}

export interface PoLine {
  rfq_item: number;
  description: string;
  quantity: number;
  unit: string;
  unit_price: number | null;
  line_total: number | null;
}

export interface PurchaseOrder {
  po_number: string;
  supplier_id: string;
  supplier_name: string;
  supplier_email: string;
  lines: PoLine[];
  extra_costs: Array<{ kind: string; description: string; amount: number }>;
  subtotal: number | null;
  total: number | null;
  currency: string;
  incoterm: string | null;
  lead_time_days: number | null;
  payment_terms: string | null;
  required_by: string | null;
  delivery_site: string;
  cost_center: string | null;
  warnings: Array<QuoteIssue | string>;
}

export interface Questions {
  to: string | null;
  subject: string;
  body: string;
  needed: string[];
  status: "DRAFT" | "SENT" | "ANSWERED";
  approved_by: string | null;
  sent_at: string | null;
}

export interface FollowUp {
  at: string;
  source: string;
  kind: "CORRECTION" | "DUPLICATE" | "CANCELLATION" | "OTHER";
  summary: string;
  changes: Array<{ field: string; item?: number; old: unknown; new: unknown }>;
  rejected_changes: string[];
  status: "APPLIED" | "NEEDS_BUYER" | "RECORDED";
  detail: string;
}

export interface ChangeRequest {
  at: string;
  by: string;
  target: "RFQ" | "PO";
  comment: string;
  note: string;
}

export interface Step {
  key: string;
  label: string;
  status: StepStatus;
}

export interface CaseData {
  case_id: string;
  created_at: string;
  state: string;
  inbound: { file_name?: string | null; source_format?: string; metadata?: Record<string, string> } | null;
  purchase_request: PurchaseRequest;
  decision: { action: string; reasons: string[] };
  rfq_versions: Rfq[];
  approval: Approval | null;
  agent_trajectory: Array<{ at: string; tool: string; output: unknown; is_error: boolean }>;
  agent_note: string | null;
  quotes: Quote[];
  comparison: Comparison | null;
  selection: { supplier_id: string; rank: number | null; selected_by: string; selected_at: string; reason: string | null } | null;
  po_versions: PurchaseOrder[];
  po_approval: Approval | null;
  follow_ups: FollowUp[];
  change_requests: ChangeRequest[];
  questions: Questions[];
}

export interface SupplierInfo {
  name: string;
  email: string;
  city: string;
  country: string;
}

export interface CaseDetail {
  card: Card;
  steps: Step[];
  case: CaseData;
  suppliers: Record<string, string>;
  supplier_info: Record<string, SupplierInfo>;
  outgoing: {
    rfq: { subjects: Record<string, string>; body: string } | null;
    po: { to: string; subject: string; body: string } | null;
  };
  min_quotes: number;
  timeline: ActivityEvent[];
  cost: { cost_usd: number; calls: number; input_tokens: number; output_tokens: number; by_purpose: Record<string, { calls: number; cost_usd: number }> };
  files: string[];
  po_formats: string[];
  can_invite: boolean;
  can_correct: boolean;
  can_add_quote: boolean;
  can_close_reception: boolean;
}
