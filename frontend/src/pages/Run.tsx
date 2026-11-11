import { useMutation } from "@tanstack/react-query"
import { AlertTriangle, ArrowRight, Check, Database, FileUp, FileWarning, RotateCw, Sparkles, X } from "lucide-react"
import { motion, useReducedMotion } from "motion/react"
import { useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router-dom"
import { toast } from "sonner"
import { focusStage } from "@/components/run/model"
import { PipelineFlow } from "@/components/run/PipelineFlow"
import { EventLog, StageDetails } from "@/components/run/StageDetails"
import { Card, CardHeader, EmptyState, ErrorState, KeyValue, PageHeader, Skeleton } from "@/components/shared/primitives"
import { Pill, SourceBadge, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { useRunStream } from "@/hooks/useRunStream"
import { api } from "@/lib/api"
import { modelLabel, money, withoutOutcome } from "@/lib/format"
import type { RunState } from "@/lib/types"
import { cn } from "@/lib/utils"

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
        actions={
          <SourceBadge
            source={(data?.source as string) ?? run.invoice.extraction_source}
            model={(data?.model as string) ?? run.invoice.extraction_model}
          />
        }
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
              <KeyValue label="Vendor record" value={(vendorStage.data?.vendor_code as string) ?? "Not verified"} />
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

function ContextStrip({ run }: { run: RunState }) {
  const dataset = run.context?.dataset
  const ai = run.context?.ai
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
      {dataset && (
        <span className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line bg-surface px-2 text-ink-2">
          <Database className="size-3.5 text-blue" aria-hidden />
          Checked against <span className="font-semibold text-ink">{dataset.name}</span>
        </span>
      )}
      {ai && (
        <span className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line bg-surface px-2 text-ink-2">
          <Sparkles className="size-3.5 text-blue" aria-hidden />
          {ai.enabled ? (
            <>
              AI reader <span className="font-semibold text-ink">{modelLabel(ai.model)}</span>
              {ai.backup_model && <span className="text-ink-4">· backup {modelLabel(ai.backup_model)}</span>}
            </>
          ) : (
            "No AI key: the local parser reads the document"
          )}
        </span>
      )}
    </div>
  )
}

export default function RunPage() {
  const { runId = "" } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const replay = Boolean((location.state as { replay?: boolean } | null)?.replay)
  const [previewFailed, setPreviewFailed] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)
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
  const selected = picked ?? focusStage(run)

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
      <ContextStrip run={run} />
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
        <section aria-label="Processing pipeline" aria-live="polite">
          <PipelineFlow run={run} live={live} selected={selected} onSelect={setPicked} />
        </section>
        <p className="px-1 text-xs text-ink-4">
          Every state above is a stored backend event with the server&apos;s own timing. Steps that finish in milliseconds
          are revealed in order so they can be read. Nothing here is simulated. Select any step for its details.
        </p>
        <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-3">
            <StageDetails run={run} stageKey={selected} />
            <EventLog events={run.events} />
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
      </div>
    </>
  )
}
