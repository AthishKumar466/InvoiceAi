import {
  AlertTriangle,
  ArrowRight,
  Check,
  CircleDashed,
  Clock3,
  Cpu,
  Database,
  FileText,
  Loader2,
  Minus,
  Scale,
  ShieldCheck,
  Sparkles,
  X,
  type LucideIcon,
} from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useEffect, useState } from "react"
import { duration, modelLabel } from "@/lib/format"
import type { RunState, StageState } from "@/lib/types"
import { cn } from "@/lib/utils"
import { PHASES, phaseState, readers, SHORT_LABELS, stageTone, type Phase, type PhaseState, type ReaderRow } from "./model"

const PHASE_ICONS: Record<Phase["key"], LucideIcon> = {
  read: FileText,
  extract: Sparkles,
  check: ShieldCheck,
  decide: Scale,
}

export function Elapsed({ from, className }: { from: string; className?: string }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100)
    return () => clearInterval(timer)
  }, [])
  return <span className={cn("tnum", className)}>{duration(Math.max(0, now - new Date(from).getTime()))}</span>
}

function Countdown({ from, ms }: { from: string; ms: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(timer)
  }, [])
  const left = Math.max(0, new Date(from).getTime() + ms - now)
  return <span className="tnum">{Math.ceil(left / 1000)}s</span>
}

/** The round status marker for a stage. */
export function StageMarker({ stage, size = "md" }: { stage: StageState; size?: "sm" | "md" }) {
  const tone = stageTone(stage)
  const box = size === "sm" ? "size-5" : "size-6"
  return (
    <span className={cn("relative z-10 flex shrink-0 items-center justify-center", box)}>
      {tone === "running" && <span className="animate-pulse-ring absolute inset-0 rounded-full bg-blue" aria-hidden />}
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={tone}
          initial={{ scale: 0.6, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ type: "spring", stiffness: 500, damping: 28 }}
          className={cn(
            "relative flex items-center justify-center rounded-full border",
            box,
            tone === "idle" && "border-line-strong bg-surface text-ink-4",
            tone === "running" && "border-blue bg-blue text-white",
            tone === "pass" && "border-success bg-success text-white",
            tone === "review" && "border-warning bg-warning text-white",
            (tone === "reject" || tone === "failed") && "border-danger bg-danger text-white",
            tone === "skipped" && "border-line-strong bg-sunken text-ink-3",
          )}
        >
          {tone === "idle" && stage.status === "not_rerun" && <CircleDashed className="size-3" aria-hidden />}
          {tone === "running" && <Loader2 className="size-3 animate-spin" aria-hidden />}
          {tone === "pass" && (
            <svg viewBox="0 0 16 16" className="size-3" aria-hidden>
              <motion.path
                d="M3.5 8.5 6.6 11.5 12.5 5"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.22, ease: "easeOut" }}
              />
            </svg>
          )}
          {tone === "review" && <AlertTriangle className="size-3" strokeWidth={2.5} aria-hidden />}
          {(tone === "reject" || tone === "failed") && <X className="size-3" strokeWidth={2.8} aria-hidden />}
          {tone === "skipped" && <Minus className="size-3" strokeWidth={2.8} aria-hidden />}
        </motion.span>
      </AnimatePresence>
    </span>
  )
}

const STATUS_TEXT: Record<string, string> = {
  waiting: "Waiting",
  running: "Running",
  completed: "Done",
  failed: "Failed",
  skipped: "Skipped",
  not_rerun: "Not re-run",
}

function StageNode({
  stage,
  selected,
  onSelect,
  live,
  last,
}: {
  stage: StageState
  selected: boolean
  onSelect: () => void
  live: boolean
  last: boolean
}) {
  const tone = stageTone(stage)
  const done = ["completed", "skipped"].includes(stage.status)
  const inactive = stage.status === "waiting" || stage.status === "not_rerun"
  return (
    <li className="relative">
      {!last && (
        <span className="absolute top-7 bottom-[-6px] left-[19px] w-px bg-line-strong" aria-hidden>
          <motion.span
            className="block w-full origin-top bg-success"
            initial={false}
            animate={{ height: done ? "100%" : "0%" }}
            transition={{ duration: 0.25 }}
          />
        </span>
      )}
      <button
        type="button"
        onClick={onSelect}
        aria-pressed={selected}
        className={cn(
          "relative flex w-full items-start gap-2.5 rounded-md px-2 py-1.5 text-left transition-colors",
          selected ? "bg-blue-soft ring-1 ring-blue-line" : "hover:bg-sunken/60",
        )}
      >
        <StageMarker stage={stage} size="sm" />
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2">
            <span className={cn("truncate text-sm font-medium", inactive ? "text-ink-3" : "text-ink")}>
              {SHORT_LABELS[stage.key] ?? stage.label}
            </span>
            <span className="tnum ml-auto shrink-0 text-2xs text-ink-4">
              {stage.status === "running" && live && stage.started_at ? (
                <Elapsed from={stage.started_at} className="font-medium text-blue" />
              ) : done || stage.status === "failed" ? (
                duration(stage.duration_ms)
              ) : (
                STATUS_TEXT[stage.status]
              )}
            </span>
          </span>
          {stage.message && !inactive && (
            <span
              className={cn(
                "line-clamp-2 text-xs",
                tone === "review" ? "text-warning-ink" : tone === "reject" || tone === "failed" ? "text-danger-ink" : "text-ink-3",
              )}
            >
              {stage.message}
            </span>
          )}
        </span>
      </button>
    </li>
  )
}

const READER_STYLES: Record<ReaderRow["state"], { label: string; className: string }> = {
  standby: { label: "Standing by", className: "text-ink-4" },
  waiting: { label: "Waiting for a slot", className: "text-warning-ink" },
  asking: { label: "Reading", className: "text-blue" },
  failed: { label: "Failed", className: "text-danger-ink" },
  answered: { label: "Read the fields", className: "text-success-ink" },
  cached: { label: "Saved result", className: "text-success-ink" },
  used: { label: "Read the fields", className: "text-ink-2" },
  not_needed: { label: "Not needed", className: "text-ink-4" },
  off: { label: "Off", className: "text-ink-4" },
}

function ReaderLine({ row, live }: { row: ReaderRow; live: boolean }) {
  const style = READER_STYLES[row.state]
  const busy = row.state === "asking" || row.state === "waiting"
  const good = row.state === "answered" || row.state === "cached" || row.state === "used"
  return (
    <li
      className={cn(
        "flex items-center gap-2 rounded-md border px-2 py-1.5 transition-colors duration-300",
        busy && "border-blue-line bg-blue-soft",
        good && row.role !== "local" && "border-success-line bg-success-soft/60",
        good && row.role === "local" && "border-line-strong bg-sunken",
        row.state === "failed" && "border-danger-line bg-danger-soft/50",
        !busy && !good && row.state !== "failed" && "border-line bg-surface",
      )}
    >
      <span
        className={cn(
          "flex size-6 shrink-0 items-center justify-center rounded-md",
          row.role === "local" ? "bg-sunken text-ink-3" : "bg-blue-soft text-blue",
        )}
      >
        {row.role === "local" ? <Cpu className="size-3.5" aria-hidden /> : <Sparkles className="size-3.5" aria-hidden />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5">
          <span className="truncate text-xs font-semibold text-ink" title={row.name}>
            {row.role === "local" ? row.name : modelLabel(row.name)}
          </span>
          {row.role !== "local" && (
            <span className="rounded-sm bg-surface px-1 text-2xs font-medium text-ink-3 ring-1 ring-line">
              {row.role === "main" ? "Main" : "Backup"}
            </span>
          )}
        </span>
        <span className={cn("flex items-center gap-1 text-2xs font-medium", style.className)}>
          {row.state === "asking" && <Loader2 className="size-3 animate-spin" aria-hidden />}
          {row.state === "waiting" && <Clock3 className="size-3" aria-hidden />}
          {row.state === "failed" && <X className="size-3" aria-hidden />}
          {good && <Check className="size-3" aria-hidden />}
          {row.detail && row.state === "failed" ? row.detail : style.label}
          {row.state === "used" && row.detail && <span className="font-normal text-ink-4">· {row.detail}</span>}
          {row.state === "cached" && <span className="font-normal text-ink-4">· no API call</span>}
        </span>
      </span>
      <span className="tnum shrink-0 text-2xs text-ink-3">
        {row.state === "asking" && live && row.since && <Elapsed from={row.since} />}
        {row.state === "waiting" && live && row.since && row.ms !== null && <Countdown from={row.since} ms={row.ms} />}
        {(row.state === "answered" || row.state === "failed") && row.ms !== null && duration(row.ms)}
      </span>
    </li>
  )
}

function AiNode({
  run,
  stage,
  selected,
  onSelect,
  live,
}: {
  run: RunState
  stage: StageState
  selected: boolean
  onSelect: () => void
  live: boolean
}) {
  const rows = readers(stage, run.context?.ai)
  const score = stage.data?.evidence_score as number | undefined
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onSelect}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          onSelect()
        }
      }}
      aria-pressed={selected}
      aria-label="AI extraction: show details"
      className={cn(
        "cursor-pointer rounded-md p-2 transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring",
        selected ? "bg-blue-soft/60 ring-1 ring-blue-line" : "hover:bg-sunken/50",
      )}
    >
      <div className="mb-2 flex items-center gap-2">
        <StageMarker stage={stage} size="sm" />
        <span className="text-sm font-medium text-ink">Who is reading</span>
        <span className="tnum ml-auto text-2xs text-ink-4">
          {stage.status === "running" && live && stage.started_at ? (
            <Elapsed from={stage.started_at} className="font-medium text-blue" />
          ) : stage.status === "completed" ? (
            duration(stage.duration_ms)
          ) : (
            STATUS_TEXT[stage.status]
          )}
        </span>
      </div>
      {stage.status !== "not_rerun" && (
        <ul className="space-y-1.5" aria-label="Readers, in the order they are tried">
          {rows.map((row) => (
            <ReaderLine key={row.key} row={row} live={live} />
          ))}
        </ul>
      )}
      {stage.status === "completed" && score !== undefined && (
        <p className="mt-2 text-xs text-ink-3">
          Evidence score <span className="tnum font-semibold text-ink">{score}</span> of 100: every value is looked up
          on the page.
        </p>
      )}
      {stage.status === "not_rerun" && <p className="mt-2 text-xs text-ink-3">Not re-run: the corrected values are used.</p>}
    </div>
  )
}

function PhaseArrow({ from, to }: { from: PhaseState; to: PhaseState }) {
  const flowing = from === "done" && to === "active"
  const filled = from === "done" || from === "not_rerun"
  return (
    <div className="flex items-center justify-center py-1 lg:px-0 lg:py-0" aria-hidden>
      <span
        className={cn(
          "relative block h-5 w-0.5 rounded-full lg:h-0.5 lg:w-6",
          flowing
            ? "bg-[repeating-linear-gradient(180deg,var(--accent-blue)_0_7px,transparent_7px_14px)] animate-[flow-down_0.9s_linear_infinite] motion-reduce:animate-none lg:animate-flow lg:bg-[repeating-linear-gradient(90deg,var(--accent-blue)_0_7px,transparent_7px_14px)]"
            : filled
              ? "bg-success"
              : "bg-line-strong",
        )}
      />
      <ArrowRight
        className={cn("size-3.5 rotate-90 lg:rotate-0", flowing ? "text-blue" : filled ? "text-success" : "text-ink-4")}
        strokeWidth={2.5}
      />
    </div>
  )
}

function PhaseCard({
  phase,
  state,
  index,
  subtitle,
  children,
}: {
  phase: Phase
  state: PhaseState
  index: number
  subtitle: React.ReactNode
  children: React.ReactNode
}) {
  const Icon = PHASE_ICONS[phase.key]
  return (
    <section
      aria-label={phase.title}
      className={cn(
        "flex min-w-0 flex-col rounded-lg border bg-surface transition-[border-color,box-shadow] duration-300",
        state === "active" ? "border-blue-line shadow-[0_0_0_3px_var(--accent-soft)]" : "border-line",
        state === "failed" && "border-danger-line",
      )}
    >
      <header className="flex items-start gap-2 border-b border-line px-3 py-2.5">
        <span
          className={cn(
            "flex size-7 shrink-0 items-center justify-center rounded-md transition-colors",
            state === "active" ? "bg-blue text-white" : state === "done" ? "bg-success-soft text-success" : "bg-sunken text-ink-3",
          )}
        >
          <Icon className="size-3.5" aria-hidden />
        </span>
        <div className="min-w-0">
          <p className="text-2xs font-medium tracking-wide text-ink-4 uppercase">Step {index + 1}</p>
          <h3 className="text-sm leading-tight font-semibold text-ink">{phase.title}</h3>
          <p className="truncate text-xs text-ink-3">{subtitle}</p>
        </div>
      </header>
      <div className="flex-1 p-1.5">{children}</div>
    </section>
  )
}

/**
 * The pipeline as a flow: read the document, let the AI extract the fields, check them
 * against the selected company's data, decide. Every state shown comes from a stored event.
 */
export function PipelineFlow({
  run,
  live,
  selected,
  onSelect,
}: {
  run: RunState
  live: boolean
  selected: string
  onSelect: (key: string) => void
}) {
  const byKey = Object.fromEntries(run.stages.map((stage) => [stage.key, stage]))
  const states = PHASES.map((phase) => phaseState(phase, run.stages))
  const dataset = run.context?.dataset
  const ai = run.context?.ai
  const outcome = byKey.decision?.data?.outcome as string | undefined

  const subtitles: Record<Phase["key"], React.ReactNode> = {
    read: "PyMuPDF text layer, Tesseract OCR if scanned",
    extract: ai?.enabled ? `${modelLabel(ai.model)} reads; it never decides` : "Local parser; no AI key configured",
    check: dataset ? (
      <span className="inline-flex items-center gap-1">
        <Database className="size-3 text-blue" aria-hidden />
        {dataset.name}
      </span>
    ) : (
      "Vendor master and purchase orders"
    ),
    decide: "Python rules with exact decimal maths",
  }

  return (
    <div className="grid grid-cols-1 items-stretch lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1.15fr)_auto_minmax(0,1.1fr)_auto_minmax(0,0.8fr)]">
      {PHASES.map((phase, index) => (
        <div key={phase.key} className="contents">
          {index > 0 && <PhaseArrow from={states[index - 1]} to={states[index]} />}
          <PhaseCard phase={phase} state={states[index]} index={index} subtitle={subtitles[phase.key]}>
            {phase.key === "extract" && byKey.field_extraction ? (
              <AiNode
                run={run}
                stage={byKey.field_extraction}
                selected={selected === "field_extraction"}
                onSelect={() => onSelect("field_extraction")}
                live={live}
              />
            ) : (
              <ul className="space-y-0.5">
                {phase.stages
                  .filter((key) => byKey[key])
                  .map((key, position, list) => (
                    <StageNode
                      key={key}
                      stage={byKey[key]}
                      selected={selected === key}
                      onSelect={() => onSelect(key)}
                      live={live}
                      last={position === list.length - 1}
                    />
                  ))}
              </ul>
            )}
            {phase.key === "check" && dataset && (
              <p className="tnum px-2 pt-1 pb-1 text-2xs text-ink-4">
                {dataset.vendors} vendors · {dataset.purchase_orders} POs · {dataset.po_lines} PO lines
              </p>
            )}
            {phase.key === "decide" && outcome && (
              <motion.p
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                className={cn(
                  "mx-2 mt-1 mb-1 rounded-md px-2 py-1.5 text-center text-xs font-semibold",
                  outcome === "APPROVED" && "bg-success-soft text-success-ink",
                  outcome === "NEEDS_REVIEW" && "bg-warning-soft text-warning-ink",
                  outcome === "REJECTED" && "bg-danger-soft text-danger-ink",
                )}
              >
                {outcome === "APPROVED" ? "Approved" : outcome === "NEEDS_REVIEW" ? "Needs review" : "Rejected"}
              </motion.p>
            )}
          </PhaseCard>
        </div>
      ))}
    </div>
  )
}
