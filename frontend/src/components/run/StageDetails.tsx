import { ChevronDown, Clock3, Cpu, Database, ScrollText, Sparkles, TriangleAlert, X } from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useState } from "react"
import { Card } from "@/components/shared/primitives"
import { OutcomeIcon } from "@/components/shared/status"
import { clock, duration, fileSize, modelLabel, money, shortHash } from "@/lib/format"
import type { Activity, RunEvent, RunState, StageState } from "@/lib/types"
import { cn } from "@/lib/utils"
import { SHORT_LABELS } from "./model"
import { StageMarker } from "./PipelineFlow"

const STATUS_TEXT: Record<string, string> = {
  waiting: "Waiting",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  skipped: "Skipped",
  not_rerun: "Not re-run",
}

const COVERAGE: Record<string, string> = {
  full: "Every line matched",
  partial: "Some lines matched",
  bundled_full: "One bundled line covers the PO",
  bundled_partial: "Bundled line covers part of the PO",
  none: "No lines matched",
}

const METHOD: Record<string, string> = {
  tax_id: "Tax ID and name agree",
  exact_name: "Exact name, no tax ID",
  tax_id_name_conflict: "Tax ID and name disagree",
  name_tax_id_conflict: "Name matches, tax ID differs",
  fuzzy: "Similar name only",
  ambiguous: "Several similar vendors",
  none: "Not found",
  exact: "Exact PO number",
  ocr_folded: "PO number after OCR correction",
  implied: "Implied from vendor and lines",
  missing: "No PO reference",
  not_found: "PO not found",
}

/** The facts a stage recorded, as label and value pairs. */
function facts(stage: StageState, currency: string | null): [string, string][] {
  const data = stage.data ?? {}
  const amount = (value: unknown) => (typeof value === "string" && value !== "" ? money(value, currency) : null)
  const rows: [string, unknown][] = []
  switch (stage.key) {
    case "file_validation":
      rows.push(["Pages", data.pages], ["Size", typeof data.size_bytes === "number" ? fileSize(data.size_bytes) : null])
      rows.push(["SHA-256", typeof data.sha256 === "string" ? shortHash(data.sha256) : null])
      break
    case "pdf_extraction":
      rows.push(["Words in text layer", data.words], ["Usable text", data.has_text_layer === undefined ? null : data.has_text_layer ? "Yes" : "No"])
      break
    case "ocr":
      rows.push(["Words read", data.words], ["Mean confidence", data.mean_confidence !== undefined ? `${data.mean_confidence}%` : null])
      break
    case "field_extraction":
      rows.push(["Read by", data.source === "local" ? "Local parser" : modelLabel(data.model as string) || null])
      rows.push(["Sent as", data.mode === "pdf" ? "The PDF itself" : data.mode === "text" ? "Document text" : null])
      rows.push(["Evidence score", data.evidence_score !== undefined ? `${data.evidence_score} of 100` : null])
      rows.push(["Line items", data.line_items])
      break
    case "vendor_verification":
      rows.push(["Vendor", data.vendor_name ? `${data.vendor_name} (${data.vendor_code})` : stage.status === "completed" ? "Not verified" : null])
      rows.push(["How", METHOD[String(data.method)] ?? null])
      break
    case "po_matching":
      rows.push(["Purchase order", data.po_number ?? (stage.status === "completed" ? "Not identified" : null)])
      rows.push(["How", METHOD[String(data.method)] ?? null], ["Lines", COVERAGE[String(data.coverage)] ?? null])
      break
    case "duplicate_detection":
      rows.push(["Result", typeof data.classification === "string" ? data.classification.replace(/_/g, " ") : null])
      rows.push(["Similar invoices", Array.isArray(data.matches) ? data.matches.length : null])
      break
    case "financial_validation":
      rows.push(
        ["Invoice value before tax", amount(data.net_amount)],
        ["At PO prices", amount(data.expected_amount)],
        ["Variance", amount(data.variance)],
      )
      break
    case "decision":
      rows.push(["Outcome", typeof data.outcome === "string" ? data.outcome.replace("_", " ").toLowerCase() : null])
      rows.push(["Rules executed", data.rules_executed])
      break
  }
  return rows
    .filter(([, value]) => value !== null && value !== undefined && value !== "")
    .map(([label, value]) => [label, String(value)])
}

function ActivityIcon({ step }: { step: Activity }) {
  const kind = step.data?.kind
  if (kind === "queue") return <Clock3 className="size-3.5 text-warning" aria-hidden />
  if (kind === "attempt_failed") return <X className="size-3.5 text-danger" aria-hidden />
  if (kind === "local") return <Cpu className="size-3.5 text-ink-3" aria-hidden />
  if (kind === "cache") return <Database className="size-3.5 text-success" aria-hidden />
  if (kind === "attempt_ok") return <Sparkles className="size-3.5 text-success" aria-hidden />
  return <Sparkles className="size-3.5 text-blue" aria-hidden />
}

function offset(from: string | null, at: string): string {
  if (!from) return ""
  return `+${duration(Math.max(0, new Date(at).getTime() - new Date(from).getTime()))}`
}

export function StageDetails({ run, stageKey }: { run: RunState; stageKey: string }) {
  const stage = run.stages.find((item) => item.key === stageKey)
  if (!stage) return null
  const rules = stage.data?.rules?.filter((rule) => rule.outcome !== "skipped") ?? []
  const skipped = (stage.data?.rules?.length ?? 0) - rules.length
  const rows = facts(stage, run.invoice.currency)
  return (
    <Card className="min-w-0">
      <div className="flex items-start gap-2.5 border-b border-line px-4 py-3">
        <StageMarker stage={stage} />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-ink">{stage.label}</h2>
          <p className="tnum text-xs text-ink-3">
            {STATUS_TEXT[stage.status]}
            {stage.duration_ms !== null && ` in ${duration(stage.duration_ms)}`}
            {stage.finished_at && ` · finished ${clock(stage.finished_at)}`}
          </p>
        </div>
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={stage.key}
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.15 }}
          className="space-y-3 px-4 py-3"
        >
          {stage.message && <p className="text-sm text-ink-2">{stage.message}</p>}
          {!stage.message && stage.status === "waiting" && (
            <p className="text-sm text-ink-3">This stage has not started yet.</p>
          )}

          {stage.activity.length > 0 && (
            <div>
              <p className="mb-1.5 text-2xs font-medium tracking-wide text-ink-4 uppercase">Step by step</p>
              <ol className="space-y-1.5" aria-label="Steps inside this stage">
                {stage.activity.map((step, index) => (
                  <motion.li
                    key={`${step.at}-${index}`}
                    initial={{ opacity: 0, x: -4 }}
                    animate={{ opacity: 1, x: 0 }}
                    className="flex gap-2 text-xs"
                  >
                    <span className="mt-px">
                      <ActivityIcon step={step} />
                    </span>
                    <span className="min-w-0 flex-1 text-ink-2">{step.message}</span>
                    <span className="tnum shrink-0 text-ink-4">{offset(stage.started_at, step.at)}</span>
                  </motion.li>
                ))}
              </ol>
            </div>
          )}

          {rows.length > 0 && (
            <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 rounded-md bg-surface-muted px-3 py-2.5 text-xs sm:grid-cols-2">
              {rows.map(([label, value]) => (
                <div key={label} className="flex min-w-0 justify-between gap-2 sm:block">
                  <dt className="text-ink-4">{label}</dt>
                  <dd className="truncate font-medium text-ink first-letter:uppercase">{value}</dd>
                </div>
              ))}
            </dl>
          )}

          {rules.length > 0 && (
            <div>
              <p className="mb-1.5 text-2xs font-medium tracking-wide text-ink-4 uppercase">
                Checks{skipped > 0 && <span className="normal-case"> · {skipped} not applicable</span>}
              </p>
              <ul className="space-y-1.5">
                {rules.map((rule) => (
                  <li key={rule.code} className="flex gap-2 text-xs">
                    <OutcomeIcon outcome={rule.outcome} className="mt-px size-3.5 shrink-0" />
                    <span className="min-w-0 text-ink-2">
                      <span className="font-medium text-ink">{rule.name}</span>
                      <span className="text-ink-4"> · {rule.code}</span>
                      <br />
                      {rule.message}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {stage.status === "failed" && (
            <p className="flex items-center gap-1.5 text-xs text-danger-ink">
              <TriangleAlert className="size-3.5" aria-hidden />
              The document was not decided. It can be processed again.
            </p>
          )}
        </motion.div>
      </AnimatePresence>
    </Card>
  )
}

const EVENT_TONES: Record<string, string> = {
  running: "text-blue",
  progress: "text-ink-3",
  completed: "text-success-ink",
  skipped: "text-ink-4",
  failed: "text-danger-ink",
}

/** Every stored event of the run, in order, with the server's own timestamps. */
export function EventLog({ events }: { events: RunEvent[] }) {
  const [open, setOpen] = useState(false)
  return (
    <Card>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-4 py-3 text-left"
      >
        <ScrollText className="size-4 text-ink-3" aria-hidden />
        <span className="text-sm font-semibold text-ink">Event log</span>
        <span className="tnum text-xs text-ink-3">{events.length} stored events</span>
        <ChevronDown className={cn("ml-auto size-4 text-ink-3 transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="overflow-hidden"
          >
            <ol className="scroll-thin max-h-[320px] overflow-y-auto border-t border-line px-4 py-2 font-mono text-2xs leading-5">
              {events.map((event) => (
                <li key={event.seq} className="grid grid-cols-[86px_92px_70px_minmax(0,1fr)] gap-2 max-sm:grid-cols-[76px_minmax(0,1fr)]">
                  <span className="text-ink-4">{clock(event.created_at)}</span>
                  <span className="truncate text-ink-2 max-sm:hidden">{SHORT_LABELS[event.stage] ?? event.stage}</span>
                  <span className={cn("max-sm:hidden", EVENT_TONES[event.status] ?? "text-ink-3")}>{event.status}</span>
                  <span className="truncate text-ink-3" title={event.message}>
                    {event.message}
                  </span>
                </li>
              ))}
            </ol>
          </motion.div>
        )}
      </AnimatePresence>
    </Card>
  )
}
