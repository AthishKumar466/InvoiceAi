// Pure helpers that turn a run's stored events into what the pipeline view shows.
// Kept free of React so they can be unit tested.
import type { Activity, RunContext, RunState, StageState } from "@/lib/types"

export type Tone = "pass" | "review" | "reject" | "failed" | "skipped" | "idle" | "running"

export function stageTone(stage: StageState): Tone {
  if (stage.status === "failed") return "failed"
  if (stage.status === "running") return "running"
  if (stage.status === "skipped") return "skipped"
  if (stage.status !== "completed") return "idle"
  const result = stage.data?.result
  if (result === "reject") return "reject"
  if (result === "review") return "review"
  return "pass"
}

export const SHORT_LABELS: Record<string, string> = {
  file_validation: "File check",
  pdf_extraction: "Text layer",
  ocr: "OCR",
  field_extraction: "AI extraction",
  vendor_verification: "Vendor",
  po_matching: "Purchase order",
  duplicate_detection: "Duplicates",
  financial_validation: "Financials",
  decision: "Decision",
}

export interface Phase {
  key: "read" | "extract" | "check" | "decide"
  title: string
  stages: string[]
}

export const PHASES: Phase[] = [
  { key: "read", title: "Read the document", stages: ["file_validation", "pdf_extraction", "ocr"] },
  { key: "extract", title: "Extract the fields", stages: ["field_extraction"] },
  {
    key: "check",
    title: "Check the data",
    stages: ["vendor_verification", "po_matching", "duplicate_detection", "financial_validation"],
  },
  { key: "decide", title: "Decide", stages: ["decision"] },
]

export type PhaseState = "idle" | "active" | "done" | "failed" | "not_rerun"

export function phaseState(phase: Phase, stages: StageState[]): PhaseState {
  const own = stages.filter((stage) => phase.stages.includes(stage.key))
  if (own.length === 0) return "idle"
  if (own.every((stage) => stage.status === "not_rerun")) return "not_rerun"
  if (own.some((stage) => stage.status === "failed")) return "failed"
  if (own.some((stage) => stage.status === "running")) return "active"
  if (own.every((stage) => ["completed", "skipped", "not_rerun"].includes(stage.status))) return "done"
  if (own.some((stage) => stage.status !== "waiting")) return "active"
  return "idle"
}

/** The stage to show in the details panel when the reader has not picked one. */
export function focusStage(run: RunState): string {
  const running = run.stages.find((stage) => stage.status === "running")
  if (running) return running.key
  const failed = run.stages.find((stage) => stage.status === "failed")
  if (failed) return failed.key
  const flagged = run.stages.find((stage) => stage.key !== "decision" && ["reject", "review"].includes(String(stage.data?.result)))
  if (flagged) return flagged.key
  const done = [...run.stages].reverse().find((stage) => stage.status === "completed")
  return done?.key ?? "file_validation"
}

// Who read the document: one row per model, then the local parser.

export type ReaderState = "standby" | "asking" | "failed" | "answered" | "cached" | "waiting" | "used" | "not_needed" | "off"

export interface ReaderRow {
  key: string
  name: string
  role: "main" | "backup" | "local"
  state: ReaderState
  detail: string | null
  since: string | null
  ms: number | null
}

export const ERROR_LABELS: Record<string, string> = {
  server: "Overloaded",
  timeout: "Timed out",
  rate_limit: "Rate limited",
  quota: "Free quota used up",
  invalid_key: "Key rejected",
  malformed: "Unusable answer",
  network: "Unreachable",
  bad_request: "Request rejected",
  unknown: "Failed",
  local_limit: "Daily limit reached",
  local_minute_limit: "Per-minute limit reached",
  missing_key: "No API key",
  disabled: "AI turned off",
}

export function readers(stage: StageState | undefined, ai: RunContext["ai"] | undefined): ReaderRow[] {
  const activity: Activity[] = stage?.activity ?? []
  const finished = stage ? ["completed", "failed", "skipped"].includes(stage.status) : false
  const running = stage?.status === "running"
  const source = stage?.data?.source as string | undefined
  const models = [ai?.model, ai?.backup_model].filter((model): model is string => Boolean(model))
  // Models seen in events come first, in case the settings changed after this run.
  for (const step of activity) {
    if (step.data?.model && !models.includes(step.data.model)) models.push(step.data.model)
  }

  const rows: ReaderRow[] = models.map((model, index) => {
    const role: ReaderRow["role"] = index === 0 ? "main" : "backup"
    const row: ReaderRow = { key: model, name: model, role, state: "standby", detail: null, since: null, ms: null }
    if (ai && !ai.enabled && !activity.some((step) => step.data?.model === model)) {
      return { ...row, state: "off", detail: "Not configured" }
    }
    for (const step of activity) {
      if (step.data?.model !== model) continue
      const kind = step.data.kind
      if (kind === "attempt") Object.assign(row, { state: running ? "asking" : "failed", detail: null, since: step.at })
      if (kind === "attempt_failed")
        Object.assign(row, { state: "failed", detail: ERROR_LABELS[step.data.error ?? "unknown"] ?? "Failed", ms: step.data.ms ?? null })
      if (kind === "attempt_ok") Object.assign(row, { state: "answered", ms: step.data.ms ?? null, detail: null })
      if (kind === "cache") Object.assign(row, { state: "cached", detail: "Saved result, no call" })
    }
    if (row.state === "standby" && finished) row.state = "not_needed"
    return row
  })

  const queued = [...activity].reverse().find((step) => step.data?.kind === "queue")
  const lastKind = activity.at(-1)?.data?.kind
  if (running && queued && lastKind === "queue") {
    const next = rows.find((row) => row.state === "standby")
    if (next) Object.assign(next, { state: "waiting", since: queued.at, ms: Math.round((queued.data?.seconds ?? 0) * 1000) })
  }

  const localStep = activity.find((step) => step.data?.kind === "local")
  const local: ReaderRow = {
    key: "local",
    name: "Local parser",
    role: "local",
    state: localStep || source === "local" ? "used" : finished ? "not_needed" : "standby",
    detail: localStep ? (ERROR_LABELS[localStep.data?.reason ?? ""] ?? null) : null,
    since: localStep?.at ?? null,
    ms: null,
  }
  return [...rows, local]
}

/** The reader that produced the fields, or is producing them now. */
export function activeReader(rows: ReaderRow[]): ReaderRow | undefined {
  return (
    rows.find((row) => row.state === "asking" || row.state === "waiting") ??
    rows.find((row) => row.state === "answered" || row.state === "cached" || row.state === "used")
  )
}
