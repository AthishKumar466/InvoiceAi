// API shapes. Money and quantities are strings: the server sends exact decimals and
// the browser only ever formats them, never does arithmetic on them.

export type InvoiceStatus = "RECEIVED" | "PROCESSING" | "APPROVED" | "NEEDS_REVIEW" | "REJECTED" | "FAILED"
export type RuleOutcome = "pass" | "info" | "review" | "reject" | "skipped"
export type StageStatus = "waiting" | "running" | "completed" | "failed" | "skipped" | "not_rerun"
export type Scope = "all" | "seed" | "live"

export interface InvoiceSummary {
  id: string
  invoice_number: string | null
  vendor_name: string | null
  vendor_id: string | null
  vendor_verified: boolean
  invoice_date: string | null
  due_date: string | null
  po_reference: string | null
  po_number: string | null
  currency: string | null
  total_amount: string | null
  status: InvoiceStatus
  review_state: string | null
  source: "seed" | "upload"
  file_name: string
  extraction_source: string | null
  extraction_method: string | null
  extraction_model: string | null
  evidence_score: number | null
  dataset_id: number
  dataset_name: string | null
  submitted_at: string
  decided_at: string | null
  processing_ms: number | null
}

export interface Paged<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface FieldEvidence {
  status: "verified" | "corrected" | "weak" | "not_found" | "missing"
  page: number | null
  bbox: number[] | null
  matched_text: string | null
  ocr_confidence: number | null
}

export interface EvidenceBlock {
  fields: Record<string, FieldEvidence>
  score: number
  band: "high" | "medium" | "low"
  deductions: { points: number; reason: string }[]
  ocr_confidence: number | null
  fallback_reason: string | null
  fallback_kind: string | null
  mode: string | null
  ai_attempts?: AiAttempt[]
}

/** One request to Google for a document: which model, as main or backup, and how it went. */
export interface AiAttempt {
  model: string
  role: "main" | "backup"
  outcome: string
  ms: number
}

export interface DecisionReason {
  code: string
  name: string
  stage: string
  outcome: RuleOutcome
  message: string
}

export interface Decision {
  id: number
  outcome: "APPROVED" | "NEEDS_REVIEW" | "REJECTED"
  recommended_outcome: string | null
  summary: string
  reasons: DecisionReason[]
  rules_executed: number
  calculations: Record<string, string | null> | null
  decided_by: string
  is_current: boolean
  run_id: string | null
  created_at: string
}

export interface ValidationRule {
  code: string
  name: string
  stage: string
  outcome: RuleOutcome
  message: string
  evidence: Record<string, unknown> | null
  calculation: Record<string, unknown> | null
}

export interface PoLine {
  id: number
  line_no: number
  sku: string | null
  description: string
  unit: string | null
  quantity: string
  unit_price: string
  line_total: string
  consumed_quantity: string
  consumed_amount: string
  remaining_quantity: string
  remaining_amount: string
}

export interface PurchaseOrder {
  id: number
  po_number: string
  vendor_id: string
  vendor_code: string
  vendor_name: string
  po_date: string
  valid_until: string
  status: string
  currency: string
  approved_amount: string
  consumed_amount: string
  remaining_amount: string
  tax_rate_pct: string
  tolerance_pct: string
  department: string | null
  description: string | null
  is_demo: boolean
  line_count: number
}

export interface PurchaseOrderDetail extends PurchaseOrder {
  line_items: PoLine[]
  invoices: (InvoiceSummary & { allocated_amount: string | null })[]
  pending_review_value: string | null
}

export interface ComparisonLine {
  line_no: number
  description: string | null
  sku: string | null
  quantity: string | null
  unit_price: string | null
  net_unit_price: string | null
  line_total: string | null
  match_status: string | null
  match_score: number | null
  price_variance_pct: string | null
  price_over_tolerance: boolean
  po_line: PoLine | null
}

export interface PoComparison {
  po: PurchaseOrder
  lines: ComparisonLine[]
  unbilled_po_lines: PoLine[]
}

export interface ReviewAction {
  id: number
  action: string
  reviewer: string
  field: string | null
  old_value: string | null
  new_value: string | null
  comment: string | null
  is_override: boolean
  created_at: string
}

export interface ExceptionItem {
  id: number
  invoice_id: string
  invoice_number: string | null
  vendor_name: string | null
  invoice_status: InvoiceStatus
  currency: string | null
  total_amount: string | null
  source: "seed" | "upload"
  exception_type: string
  severity: string
  rule_code: string
  title: string
  detail: string
  status: "open" | "resolved"
  resolved_by: string | null
  resolved_at: string | null
  resolution: string | null
  created_at: string
}

export interface Vendor {
  id: string
  /** The vendor ID as the company knows it. id is an internal key. */
  code: string
  dataset_id: number
  name: string
  tax_id: string | null
  address: string
  country: string
  allowed_currencies: string[]
  status: "approved" | "pending" | "blocked"
  status_reason: string | null
  payment_terms_days: number
  contact_email: string | null
  is_demo: boolean
  invoice_count?: number
  po_count?: number
}

export interface VendorDetail extends Vendor {
  purchase_orders: PurchaseOrder[]
  invoices: InvoiceSummary[]
}

export interface InvoiceLine {
  line_no: number
  sku: string | null
  description: string | null
  quantity: string | null
  unit_price: string | null
  line_total: string | null
  match_status: string | null
  match_score: number | null
}

export interface InvoiceDetail extends InvoiceSummary {
  vendor_name_raw: string | null
  vendor_tax_id_raw: string | null
  vendor: Vendor | null
  subtotal: string | null
  tax_amount: string | null
  page_count: number | null
  file_size: number
  file_sha256: string
  extraction: Record<string, unknown> | null
  evidence: EvidenceBlock | null
  line_items: InvoiceLine[]
  po_comparison: PoComparison | null
  decision: Decision | null
  decision_history: Decision[]
  validation: ValidationRule[]
  runs: { id: string; kind: string; status: string; started_at: string; finished_at: string | null }[]
  exceptions: ExceptionItem[]
  reviews: ReviewAction[]
}

export interface StageRule {
  code: string
  name: string
  outcome: RuleOutcome
  message: string
}

export interface StageData {
  result?: RuleOutcome
  rules?: StageRule[]
  outcome?: string
  [key: string]: unknown
}

/** A step inside a running stage, such as a model being asked or a wait for capacity. */
export interface ActivityData {
  kind: "attempt" | "attempt_failed" | "attempt_ok" | "cache" | "queue" | "local"
  model?: string
  role?: "main" | "backup"
  mode?: "text" | "pdf"
  error?: string
  next?: "retry" | "backup" | "local"
  ms?: number
  seconds?: number
  limit?: number
  reason?: string
}

export interface Activity {
  message: string
  data: ActivityData | null
  at: string
}

export interface StageState {
  key: string
  label: string
  status: StageStatus
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  message: string | null
  data: StageData | null
  activity: Activity[]
}

export interface RunContext {
  dataset: { id: number; name: string; source: string; vendors: number; purchase_orders: number; po_lines: number } | null
  ai: { enabled: boolean; model: string; backup_model: string | null; per_minute_limit: number }
}

export interface RunState {
  id: string
  invoice_id: string
  kind: "initial" | "reprocess" | "revalidation"
  status: "queued" | "running" | "completed" | "failed" | "interrupted"
  current_stage: string | null
  started_at: string
  finished_at: string | null
  error: string | null
  stages: StageState[]
  events: RunEvent[]
  last_seq: number
  invoice: InvoiceSummary
  context: RunContext
}

export interface RunEvent {
  seq: number
  stage: string
  status: StageStatus | "progress"
  message: string
  data: StageData | null
  duration_ms: number | null
  created_at: string
}

export interface BatchItem {
  run_id: string
  status: RunState["status"]
  current_stage: string | null
  latest_message: string | null
  latest_kind: ActivityData["kind"] | null
  invoice: InvoiceSummary
}

export interface Dataset {
  id: number
  name: string
  description: string | null
  source: "demo" | "upload"
  file_name: string | null
  created_by: string
  created_at: string
  vendors: number
  purchase_orders: number
  po_lines: number
  invoices: number
  deletable: boolean
}

export interface ImportIssue {
  sheet?: string | null
  row: number
  column: string | null
  message: string
}

export interface WorkbookPreview {
  valid: boolean
  file_name: string | null
  suggested_name: string
  sheets: { kind: string; label: string; title: string | null; row_count: number; error_count: number; rows: Record<string, unknown>[] }[]
  errors: ImportIssue[]
  error_total: number
  warnings: ImportIssue[]
  name_problem: string | null
  dataset: Dataset | null
}

export interface CurrencyValue {
  currency: string
  amount: string
  count: number
}

export interface MonthlyRow {
  month: string
  approved: number
  needs_review: number
  rejected: number
  total: number
}

export interface VendorInsight {
  vendor: string
  verified: boolean
  invoices: number
  approved: number
  flagged: number
  flagged_rate: number
  value_by_currency: CurrencyValue[]
}

export interface ExceptionCount {
  type: string
  label: string
  count: number
}

export interface Overview {
  scope: Scope
  counts: { seed: number; live: number }
  seeding: boolean
  totals: {
    invoices: number
    approved: number
    needs_review: number
    rejected: number
    failed: number
    in_progress: number
  }
  approval_rate: number
  value_by_currency: CurrencyValue[]
  avg_processing_ms: number | null
  monthly: MonthlyRow[]
  vendors: VendorInsight[]
  exceptions: ExceptionCount[]
  recent: InvoiceSummary[]
}

export interface AnalyticsDetails {
  scope: Scope
  rates: { decided: number; approval: number; review: number; rejection: number }
  monthly: MonthlyRow[]
  processing_by_method: { method: string; invoices: number; avg_ms: number; max_ms: number }[]
  processing_by_month: { month: string; avg_ms: number; invoices: number }[]
  vendors: VendorInsight[]
  exceptions: ExceptionCount[]
  extraction_sources: { source: string; count: number }[]
}

export interface AuditEvent {
  id: number
  invoice_id: string | null
  invoice_label?: string | null
  event_type: string
  actor: string
  summary: string
  detail: Record<string, unknown> | null
  entry_hash: string
  created_at: string
}

export interface SettingsStatus {
  application: { mode: string; name: string; demo_reset_allowed: boolean; ephemeral: boolean }
  ai: {
    provider: string
    model: string
    backup_model: string | null
    key_configured: boolean
    state: "connected" | "configured" | "not_configured" | "disabled" | "error"
    last_status: string | null
    last_status_message: string | null
    tier: string
    fallback: string
  }
  usage: {
    calls_today: number
    failures_today: number
    daily_limit: number
    per_minute_limit: number
    last_call_at: string | null
    history: { day: string; calls: number; failures: number }[]
    note: string
  }
  database: {
    connected: boolean
    dialect: string
    location: string
    invoices: number
    vendors: number
    purchase_orders: number
    cached_extractions: number
  }
  storage: { backend: string; location: string }
  ocr: { available: boolean; version: string | null }
  limits: { max_upload_mb: number; max_pdf_pages: number; uploads_per_minute: number; uploads_per_day: number }
  rules: { default_tolerance_pct: string; note: string }
  security: { access_control: boolean; secrets: string; audit: string; privacy: string }
}

export interface Sample {
  key: string
  title: string
  file_name: string
  expected_outcome: string
  expected_reason: string
  scanned: boolean
  upload_after: string[]
}

export interface ImportPreview {
  kind: string
  valid: boolean
  committed: boolean
  row_count: number
  rows: Record<string, unknown>[]
  errors: ImportIssue[]
  warnings: ImportIssue[]
}

export interface SessionState {
  authenticated: boolean
  name: string | null
  access_required: boolean
}
