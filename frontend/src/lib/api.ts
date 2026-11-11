import type {
  AnalyticsDetails,
  AuditEvent,
  BatchItem,
  Dataset,
  ExceptionItem,
  ImportPreview,
  InvoiceDetail,
  InvoiceSummary,
  Overview,
  Paged,
  PurchaseOrder,
  PurchaseOrderDetail,
  RunState,
  Sample,
  Scope,
  SessionState,
  SettingsStatus,
  Vendor,
  VendorDetail,
  WorkbookPreview,
} from "./types"

// The procurement dataset this browser is working in. Every request names it in a
// header, so lists, checks and new uploads all use the same company's data. Kept in
// localStorage only as a convenience: the server falls back to the demo company if it
// is missing or no longer exists.
const DATASET_KEY = "invoiceai.dataset"
let datasetId: number | null = readStoredDataset()

function readStoredDataset(): number | null {
  try {
    const value = Number(window.localStorage.getItem(DATASET_KEY))
    return Number.isInteger(value) && value > 0 ? value : null
  } catch {
    return null
  }
}

export function currentDatasetId(): number | null {
  return datasetId
}

export function setDatasetId(id: number | null): void {
  datasetId = id
  try {
    if (id === null) window.localStorage.removeItem(DATASET_KEY)
    else window.localStorage.setItem(DATASET_KEY, String(id))
  } catch {
    // Private windows can refuse storage. The choice then lasts until the page reloads.
  }
}

function datasetHeaders(): Record<string, string> {
  return datasetId === null ? {} : { "X-Dataset-Id": String(datasetId) }
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function failure(response: Response): Promise<ApiError> {
  let message = "Something went wrong. Please try again."
  try {
    const body = await response.json()
    if (typeof body.detail === "string") message = body.detail
  } catch {
    // Keep the general message.
  }
  return new ApiError(response.status, message)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      credentials: "same-origin",
      ...init,
      headers: { ...datasetHeaders(), ...(init?.headers as Record<string, string> | undefined) },
    })
  } catch {
    throw new ApiError(0, "The server could not be reached.")
  }
  if (!response.ok) throw await failure(response)
  return response.json() as Promise<T>
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body ?? {}),
  })
}

function query(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ""
}

export interface InvoiceFilters {
  q?: string
  status?: string
  source?: string
  vendor_id?: string
  currency?: string
  sort?: string
  direction?: "asc" | "desc"
  page?: number
  page_size?: number
}

export const api = {
  session: () => request<SessionState>("/api/auth/session"),
  signIn: (name: string, password?: string) => post<SessionState>("/api/auth/session", { name, password }),
  signOut: () => request("/api/auth/session", { method: "DELETE" }),

  invoices: (filters: InvoiceFilters) => request<Paged<InvoiceSummary>>(`/api/invoices${query({ ...filters })}`),
  facets: () => request<{ vendors: { id: string; name: string }[]; currencies: string[] }>("/api/invoices/facets"),
  invoice: (id: string) => request<InvoiceDetail>(`/api/invoices/${id}`),
  invoiceAudit: (id: string) => request<{ events: AuditEvent[] }>(`/api/invoices/${id}/audit`),
  checkHash: (sha256: string) =>
    post<{ exists: boolean; matches: InvoiceSummary[] }>("/api/invoices/check-hash", { sha256 }),
  samples: () => request<{ items: Sample[] }>("/api/invoices/samples"),
  processSample: (key: string) => post<{ invoice_id: string; run_id: string }>(`/api/invoices/samples/${key}/process`),
  reprocess: (id: string, forceRefresh = false) =>
    post<{ run_id: string; already_running: boolean }>(`/api/invoices/${id}/process`, { force_refresh: forceRefresh }),
  correct: (id: string, fields: Record<string, unknown>, lineItems: Record<string, unknown>[], comment?: string) =>
    post<{ run_id: string }>(`/api/invoices/${id}/corrections`, { fields, line_items: lineItems, comment }),
  review: (id: string, action: "approve" | "reject", comment: string, override: boolean) =>
    post(`/api/invoices/${id}/review`, { action, comment, override }),
  comment: (id: string, comment: string) => post(`/api/invoices/${id}/comments`, { comment }),

  run: (id: string) => request<RunState>(`/api/runs/${id}`),
  batch: (ids: string[]) => request<{ items: BatchItem[] }>(`/api/runs/batch${query({ ids: ids.join(",") })}`),
  activeRuns: () =>
    request<{ runs: { id: string; invoice_id: string; status: string; current_stage: string | null; file_name: string }[] }>(
      "/api/runs/active",
    ),

  exceptions: (params: { status?: string; exception_type?: string; page?: number; page_size?: number }) =>
    request<Paged<ExceptionItem> & { types: { type: string; label: string; open: number }[] }>(
      `/api/exceptions${query(params)}`,
    ),
  resolveException: (id: number, note: string) => post<ExceptionItem>(`/api/exceptions/${id}/resolve`, { note }),

  vendors: (params: { q?: string; status?: string }) => request<{ items: Vendor[] }>(`/api/vendors${query(params)}`),
  vendor: (id: string) => request<VendorDetail>(`/api/vendors/${id}`),
  purchaseOrders: (params: { q?: string; status?: string; vendor_id?: string; page?: number; page_size?: number }) =>
    request<Paged<PurchaseOrder>>(`/api/purchase-orders${query(params)}`),
  purchaseOrder: (id: string) => request<PurchaseOrderDetail>(`/api/purchase-orders/${id}`),

  datasets: () => request<{ items: Dataset[] }>("/api/datasets"),
  previewDataset: (file: File, name?: string) => {
    const form = new FormData()
    form.append("file", file)
    if (name !== undefined) form.append("name", name)
    return request<WorkbookPreview>("/api/datasets/preview", { method: "POST", body: form })
  },
  createDataset: (file: File, name: string, description?: string) => {
    const form = new FormData()
    form.append("file", file)
    form.append("name", name)
    if (description) form.append("description", description)
    return request<WorkbookPreview>("/api/datasets", { method: "POST", body: form })
  },
  deleteDataset: (id: number) => request<{ ok: boolean }>(`/api/datasets/${id}`, { method: "DELETE" }),

  importPreview: (kind: string, file: File) => upload<ImportPreview>("/api/procurement/import/preview", kind, file),
  importCommit: (kind: string, file: File) => upload<ImportPreview>("/api/procurement/import/commit", kind, file),

  audit: (params: { q?: string; event_type?: string; page?: number; page_size?: number }) =>
    request<Paged<AuditEvent> & { types: string[] }>(`/api/audit${query(params)}`),
  auditVerify: () => request<{ valid: boolean; entries: number; broken_at: number | null }>("/api/audit/verify"),

  overview: (scope: Scope) => request<Overview>(`/api/analytics/overview${query({ scope })}`),
  analytics: (scope: Scope) => request<AnalyticsDetails>(`/api/analytics/details${query({ scope })}`),

  settings: () => request<SettingsStatus>("/api/settings/status"),
  testAi: () => post<{ ok: boolean; message: string }>("/api/settings/test-ai"),
  resetDemo: () => post<{ ok: boolean; invoices: number }>("/api/admin/reset-demo"),
}

function upload<T>(path: string, kind: string, file: File): Promise<T> {
  const form = new FormData()
  form.append("kind", kind)
  form.append("file", file)
  return request<T>(path, { method: "POST", body: form })
}

/** Uses XMLHttpRequest because fetch cannot report upload progress. */
export function uploadInvoice(
  file: File,
  onProgress: (percent: number) => void,
): { promise: Promise<{ invoice_id: string; run_id: string }>; abort: () => void } {
  const xhr = new XMLHttpRequest()
  const promise = new Promise<{ invoice_id: string; run_id: string }>((resolve, reject) => {
    const form = new FormData()
    form.append("file", file)
    if (datasetId !== null) form.append("dataset_id", String(datasetId))
    xhr.open("POST", "/api/invoices/upload")
    for (const [name, value] of Object.entries(datasetHeaders())) xhr.setRequestHeader(name, value)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100))
    }
    xhr.onload = () => {
      let body: { detail?: string; invoice_id?: string; run_id?: string } = {}
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        // Handled below.
      }
      if (xhr.status >= 200 && xhr.status < 300 && body.invoice_id && body.run_id) {
        resolve({ invoice_id: body.invoice_id, run_id: body.run_id })
      } else {
        reject(new ApiError(xhr.status, body.detail ?? "The upload failed. Please try again."))
      }
    }
    xhr.onerror = () => reject(new ApiError(0, "The server could not be reached."))
    xhr.onabort = () => reject(new ApiError(0, "Upload cancelled."))
    xhr.send(form)
  })
  return { promise, abort: () => xhr.abort() }
}
