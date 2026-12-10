import { card } from "../fixtures";
import type { CaseData, CaseDetail, Quote } from "./types";

const LABELS = ["Request read", "RFQ drafted", "Your approval", "RFQ sent", "Quotes", "Comparison", "Your choice", "PO drafted", "Your approval", "PO sent"];

/** A case detail shaped like /api/cases/{id}: by default an RFQ waiting for approval (state 9). */
export function detail(over: { case?: Partial<CaseData>; card?: Parameters<typeof card>[0]; current?: number } & Partial<Omit<CaseDetail, "case" | "card">> = {}): CaseDetail {
  const { case: caseOver, card: cardOver, current = 2, ...rest } = over;
  return {
    card: card({ action: "approve_rfq", action_label: "Approve the RFQ", ...cardOver }),
    steps: LABELS.map((label, i) => ({ key: String(i), label, status: i < current ? "done" : i === current ? "current" : "pending" })),
    case: {
      case_id: "PR-26-9302",
      created_at: "2026-12-09T10:00:00Z",
      state: "RFQ_PENDING_APPROVAL",
      inbound: { file_name: "solicitud.pdf", metadata: { from: "ana@empaquesnorte.mx" } },
      purchase_request: {
        request_id: "PR-26-9302",
        requester: "Ana Salinas",
        department: "Shipping",
        delivery_site: "Planta Apodaca",
        required_by: "2026-12-18",
        cost_center: "CC-410",
        requisition_approval: "APPROVED",
        contract_reference: null,
        source_format: "email",
        items: [
          { description: "Corrugated box 40 × 30 × 25 cm", quantity: 2000, unit: "piece", specifications: "Single wall, ECT 32" },
          { description: "Box divider, 6 cells", quantity: null, unit: "piece", specifications: null },
        ],
        spec_gaps: [],
        security_flags: [],
      },
      decision: { action: "RFQ", reasons: [] },
      rfq_versions: [
        {
          rfq_id: "RFQ-2026-00418",
          supplier_ids: ["SUP-1", "SUP-2", "SUP-3"],
          items: [],
          required_by: "2026-12-18",
          delivery_site: "Planta Apodaca",
          incoterm: { rule: "FCA", named_place: "Apodaca, N.L." },
          currency: "MXN",
          response_deadline: "2026-12-14",
          message_body: "Hello,",
        },
      ],
      approval: null,
      agent_trajectory: [],
      agent_note: null,
      quotes: [],
      comparison: null,
      selection: null,
      po_versions: [],
      po_approval: null,
      follow_ups: [],
      change_requests: [],
      questions: [],
      ...caseOver,
    },
    suppliers: {},
    supplier_info: {
      "SUP-1": { name: "Cartonera del Bajío", email: "ventas@cartonerabajio.mx", city: "Querétaro", country: "MX" },
      "SUP-2": { name: "Empaques Acme", email: "cotizaciones@empaquesacme.com", city: "Monterrey", country: "MX" },
      "SUP-3": { name: "Grupo Ondupack", email: "rfq@ondupack.mx", city: "Apodaca", country: "MX" },
    },
    outgoing: { rfq: { subjects: { "SUP-1": "Request for Quotation RFQ-2026-00418 — Cartonera del Bajío" }, body: "Hello,\n\n<b>exact</b> RFQ" }, po: null },
    min_quotes: 2,
    timeline: [],
    cost: { cost_usd: 0.0123, calls: 3, input_tokens: 1000, output_tokens: 200, by_purpose: {} },
    files: [],
    po_formats: ["PDF"],
    can_invite: false,
    can_correct: true,
    can_add_quote: false,
    can_close_reception: false,
    ...rest,
  };
}

export function quote(over: Partial<Quote> = {}): Quote {
  return {
    quote_id: "Q-1",
    supplier_id: "SUP-1",
    received_at: "2026-12-10T10:00:00Z",
    status: "VALID",
    items: [],
    currency: "MXN",
    incoterm: null,
    lead_time_days: 5,
    valid_until: null,
    payment_terms: null,
    issues: [],
    error: null,
    notes: null,
    source: "EMAIL",
    added_by: null,
    payload: { from_email: "ventas@cartonerabajio.mx", subject: "Re: RFQ", body: "Precio 245 MXN" },
    ...over,
  };
}
