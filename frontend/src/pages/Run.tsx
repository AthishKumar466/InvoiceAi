import { useMutation } from "@tanstack/react-query"
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  CircleDashed,
  FileUp,
  FileWarning,
  Minus,
  RotateCw,
  X,
} from "lucide-react"
import { AnimatePresence, motion, useReducedMotion } from "motion/react"
import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router-dom"
import { toast } from "sonner"
import { Card, CardHeader, EmptyState, ErrorState, KeyValue, PageHeader, Skeleton } from "@/components/shared/primitives"
import { OutcomeIcon, Pill, SourceBadge, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { useRunStream } from "@/hooks/useRunStream"
import { api } from "@/lib/api"
import { clock, duration, money, withoutOutcome } from "@/lib/format"
import type { RunState, StageState } from "@/lib/types"
import { cn } from "@/lib/utils"

function stageTone(stage: StageState): "pass" | "review" | "reject" | "failed" | "skipped" | "idle" | "running" {
  if (stage.status === "failed") return "failed"
  if (stage.status === "running") return "running"
  if (stage.status === "skipped") return "skipped"
  if (stage.status !== "completed") return "idle"
  const result = stage.data?.result
  if (result === "reject") return "reject"
  if (result === "review") return "review"
  return "pass"
}

function Node({ stage, number }: { stage: StageState; number: number }) {
  const tone = stageTone(stage)
  return (
    <div className="relative z-10 flex size-6 shrink-0 items-center justify-center">
      {tone === "running" && <span className="animate-pulse-ring absolute inset-0 rounded-full bg-blue" aria-hidden />}
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={tone}
          initial={{ scale: 0.6, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ type: "spring", stiffness: 500, damping: 28 }}
          className={cn(
            "relative flex size-6 items-center justify-center rounded-full border text-2xs font-semibold",
            tone === "idle" && "border-line-strong bg-surface text-ink-4",
            tone === "running" && "border-blue bg-blue text-white",
            tone === "pass" && "border-success bg-success text-white",
            tone === "review" && "border-warning bg-warning text-white",
            (tone === "reject" || tone === "failed") && "border-danger bg-danger text-white",
            tone === "skipped" && "border-line-strong bg-sunken text-ink-3",
          )}
        >
          {tone === "idle" &&
            (stage.status === "not_rerun" ? <CircleDashed className="size-3.5" aria-hidden /> : number)}
          {tone === "running" && number}
          {tone === "pass" && (
            <svg viewBox="0 0 16 16" className="size-3.5" aria-hidden>
              <motion.path
                d="M3.5 8.5 6.6 11.5 12.5 5"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.22, ease: "easeOut" }}
              />
            </svg>
          )}
          {tone === "review" && <AlertTriangle className="size-3.5" strokeWidth={2.4} aria-hidden />}
          {(tone === "reject" || tone === "failed") && <X className="size-3.5" strokeWidth={2.6} aria-hidden />}
          {tone === "skipped" && <Minus className="size-3.5" strokeWidth={2.6} aria-hidden />}
        </motion.span>
      </AnimatePresence>
    </div>
  )
}

function Elapsed({ from }: { from: string }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 100)
    return () => clearInterval(timer)
  }, [])
  return <span className="tnum">{duration(Math.max(0, now - new Date(from).getTime()))}</span>
}

const STATE_LABELS: Record<string, string> = {
  waiting: "Waiting",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  skipped: "Skipped",
  not_rerun: "Not re-run",
}

function StageRow({ stage, number, last, live }: { stage: StageState; number: number; last: boolean; live: boolean }) {
  const rules = stage.data?.rules?.filter((rule) => rule.outcome !== "skipped") ?? []
  const flagged = stage.data?.result === "review" || stage.data?.result === "reject"
  const [open, setOpen] = useState(false)
  useEffect(() => setOpen(flagged), [flagged])
  const tone = stageTone(stage)
  const done = stage.status === "completed" || stage.status === "skipped"
  const inactive = stage.status === "waiting" || stage.status === "not_rerun"

  return (
    <li className="relative pb-1 last:pb-0">
      {!last && (
        <div className="absolute top-6 bottom-0 left-[11.5px] w-px bg-line-strong" aria-hidden>
          <motion.div
            className="w-full origin-top bg-success"
            initial={false}
            animate={{ height: done ? "100%" : "0%" }}
            transition={{ duration: 0.25 }}
          />
        </div>
      )}
      <div className="flex gap-3">
        <Node stage={stage} number={number} />
        <div className="min-w-0 flex-1 pb-2.5">
          <div className="flex min-h-6 flex-wrap items-center gap-x-2.5">
            <h3 className={cn("text-sm font-medium", inactive ? "text-ink-3" : "text-ink")}>{stage.label}</h3>
            <span
              className={cn(
                "text-xs",
                tone === "running" ? "font-medium text-blue" : stage.status === "failed" ? "font-medium text-danger-ink" : "text-ink-4",
              )}
            >
              {STATE_LABELS[stage.status]}
            </span>
            <span className="tnum ml-auto flex items-center gap-2 text-xs text-ink-3">
              {stage.status === "running" && live && stage.started_at && <Elapsed from={stage.started_at} />}
              {stage.finished_at && (
                <>
                  <span className="hidden text-ink-4 sm:inline">{clock(stage.finished_at)}</span>
                  <span className="rounded-sm bg-sunken px-1 py-px font-medium text-ink-2">{duration(stage.duration_ms)}</span>
                </>
              )}
            </span>
          </div>
          <AnimatePresence initial={false}>
            {stage.message && !inactive && (
              <motion.div
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                className="overflow-hidden"
              >
                <p className={cn("mt-0.5 text-sm", flagged ? "text-ink-2" : "text-ink-3")}>{stage.message}</p>
              </motion.div>
            )}
          </AnimatePresence>
          {rules.length > 0 && (
            <div className="mt-1">
              <button
                type="button"
                onClick={() => setOpen((value) => !value)}
                aria-expanded={open}
                className="inline-flex items-center gap-1 rounded-sm text-xs font-medium text-ink-3 transition-colors hover:text-ink"
              >
                {rules.length} check{rules.length === 1 ? "" : "s"}
                <ChevronDown className={cn("size-3 transition-transform duration-200", open && "rotate-180")} aria-hidden />
              </button>
              <AnimatePresence initial={false}>
                {open && (
                  <motion.ul
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.2 }}
                    className="overflow-hidden"
                  >
                    {rules.map((rule) => (
                      <li key={rule.code} className="mt-1.5 flex gap-2 text-xs">
                        <OutcomeIcon outcome={rule.outcome} className="mt-px size-3.5" />
                        <span className="min-w-0 text-ink-2">
                          <span className="font-medium text-ink">{rule.name}.</span> {rule.message}
                        </span>
                      </li>
                    ))}
                  </motion.ul>
                )}
              </AnimatePresence>
            </div>
          )}
        </div>
      </div>
    </li>
  )
}

const OUTCOME_STYLES = {
  APPROVED: { box: "border-success-line bg-success-soft", title: "Approved for payment processing", icon: Check, iconBox: "bg-success" },
  NEEDS_REVIEW: { box: "border-warning-line bg-warning-soft", title: "Needs review", icon: AlertTriangle, iconBox: "bg-warning" },
  REJECTED: { box: "border-danger-line bg-danger-soft", title: "Rejected", icon: X, iconBox: "bg-danger" },
}

function Verdict({ run }: { run: RunState }) {
  const decision = run.stages.find((stage) => stage.key === "decision")
  const outcome = decision?.data?.outcome as keyof typeof OUTCOME_STYLES | undefined
  if (!outcome) return null
  const style = OUTCOME_STYLES[outcome]
  const recommended = decision?.data?.recommended_outcome as string | undefined
  const reasonText = decision?.message
  const title =
    run.kind === "revalidation" && recommended === "APPROVED" ? "All checks pass. Your confirmation is needed." : style.title
  return (
    <motion.div
      initial={{ opacity: 0, y: 8, scale: 0.985 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: "spring", stiffness: 380, damping: 30 }}
      className={cn("flex flex-wrap items-center gap-3 rounded-lg border p-3.5", style.box)}
    >
      <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-full text-white", style.iconBox)}>
        <style.icon className="size-4.5" strokeWidth={2.5} aria-hidden />
      </span>
      <div className="min-w-[220px] flex-1">
        <p className="text-base font-semibold text-ink">{title}</p>
        <p className="text-sm text-ink-2">{withoutOutcome(reasonText)}</p>
      </div>
      <div className="flex gap-2">
        <Button variant="outline" size="sm" asChild>
          <Link to="/upload">
            <FileUp />
            Another
          </Link>
        </Button>
        <Button size="sm" asChild>
          <Link to={`/invoices/${run.invoice_id}`}>
            {outcome === "NEEDS_REVIEW" ? "Review invoice" : "Open invoice"}
            <ArrowRight />
          </Link>
        </Button>
      </div>
    </motion.div>
  )
}

function Extracted({ run, live }: { run: RunState; live: boolean }) {
  const stage = run.stages.find((item) => item.key === "field_extraction")
  const data = stage?.data
  const vendorStage = run.stages.find((item) => item.key === "vendor_verification")
  const poStage = run.stages.find((item) => item.key === "po_matching")
  return (
    <Card>
      <CardHeader
        title={live ? "Extracted so far" : "Extracted data"}
        actions={<SourceBadge source={(data?.source as string) ?? run.invoice.extraction_source} />}
      />
      <div className="px-4 pb-3">
        {!data ? (
          <div className="space-y-2.5 py-1.5" aria-hidden>
            <Skeleton className="h-3.5" />
            <Skeleton className="h-3.5 w-4/5" />
            <Skeleton className="h-3.5 w-3/5" />
          </div>
        ) : (
          <motion.dl initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="divide-y divide-line">
            <KeyValue label="Vendor" value={(data.vendor_name as string) ?? "Not readable"} />
            <KeyValue label="Invoice number" value={(data.invoice_number as string) ?? "Not readable"} />
            <KeyValue label="Total" value={money(data.total as string, data.currency as string)} />
            <KeyValue label="Line items" value={String(data.line_items ?? 0)} />
            <KeyValue label="Evidence score" value={`${data.evidence_score} of 100`} />
            {vendorStage?.status === "completed" && (
              <KeyValue label="Vendor record" value={(vendorStage.data?.vendor_id as string) ?? "Not verified"} />
            )}
            {poStage?.status === "completed" && (
              <KeyValue label="Purchase order" value={(poStage.data?.po_number as string) ?? "Not identified"} />
            )}
          </motion.dl>
        )}
      </div>
    </Card>
  )
}

export default function RunPage() {
  const { runId = "" } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const replay = Boolean((location.state as { replay?: boolean } | null)?.replay)
  const [previewFailed, setPreviewFailed] = useState(false)
  const { run, error, live } = useRunStream(runId, replay, Boolean(reduced))

  const retry = useMutation({
    mutationFn: () => api.reprocess(run!.invoice_id),
    onSuccess: ({ run_id }) => navigate(`/runs/${run_id}`, { state: { replay: true } }),
    onError: (failure) => toast.error("Could not retry", { description: failure.message }),
  })

  if (error) {
    return (
      <Card>
        <ErrorState message={error} />
      </Card>
    )
  }
  if (!run) {
    return (
      <div aria-busy="true" aria-label="Loading run">
        <Skeleton className="mb-5 h-7 w-64" />
        <Skeleton className="h-96 rounded-lg" />
      </div>
    )
  }

  const stopped = run.status === "failed" || run.status === "interrupted"
  const title = run.kind === "revalidation" ? "Re-validating corrections" : "Processing invoice"

  return (
    <>
      <PageHeader
        title={title}
        description={run.invoice.file_name}
        actions={
          <>
            {live ? (
              <Pill tone="info">
                <span className="relative mr-0.5 flex size-1.5">
                  <span className="absolute inline-flex size-full animate-ping rounded-full bg-blue opacity-70" />
                  <span className="relative inline-flex size-1.5 rounded-full bg-blue" />
                </span>
                Live
              </Pill>
            ) : stopped ? (
              <Pill tone="danger" className="capitalize">
                {run.status}
              </Pill>
            ) : (
              <StatusBadge status={run.invoice.status} />
            )}
          </>
        }
      />
      <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-3">
          {!live && <Verdict run={run} />}
          {stopped && (
            <Card className="border-danger-line">
              <EmptyState
                icon={AlertTriangle}
                title={run.status === "interrupted" ? "Processing was interrupted" : "Processing stopped"}
                description={run.error ?? undefined}
                action={
                  <Button size="sm" onClick={() => retry.mutate()} disabled={retry.isPending}>
                    <RotateCw />
                    Process again
                  </Button>
                }
                className="py-6"
              />
            </Card>
          )}
          <Card className="px-4 pt-4 pb-2">
            <ol aria-label="Processing stages" aria-live="polite">
              {run.stages.map((stage, index) => (
                <StageRow
                  key={stage.key}
                  stage={stage}
                  number={index + 1}
                  last={index === run.stages.length - 1}
                  live={live}
                />
              ))}
            </ol>
          </Card>
          <p className="px-1 text-xs text-ink-4">
            Every stage above is a stored backend event, and all times are measured on the server. Stages that finish in
            milliseconds are revealed in order so they can be read. Nothing here is simulated.
          </p>
        </div>
        <div className="space-y-3 lg:sticky lg:top-[68px]">
          <Card className="overflow-hidden">
            <div className="max-h-[300px] overflow-hidden border-b bg-sunken">
              {previewFailed ? (
                <EmptyState icon={FileWarning} title="Preview unavailable" className="py-8" />
              ) : (
                <img
                  src={`/api/invoices/${run.invoice_id}/pages/1?dpi=96`}
                  alt="First page of the invoice"
                  className="w-full"
                  onError={() => setPreviewFailed(true)}
                />
              )}
            </div>
            <p className="truncate px-3 py-2 text-xs text-ink-3">{run.invoice.file_name}</p>
          </Card>
          <Extracted run={run} live={live} />
        </div>
      </div>
    </>
  )
}
