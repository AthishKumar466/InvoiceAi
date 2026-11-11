import { useQuery } from "@tanstack/react-query"
import { ArrowRight, Clock3, Cpu, Loader2, Sparkles } from "lucide-react"
import { motion } from "motion/react"
import { Link } from "react-router-dom"
import { SHORT_LABELS } from "@/components/run/model"
import { Card, CardHeader } from "@/components/shared/primitives"
import { Pill, SourceBadge, StatusBadge } from "@/components/shared/status"
import { api } from "@/lib/api"
import { money } from "@/lib/format"
import type { BatchItem } from "@/lib/types"
import { cn } from "@/lib/utils"

const FINISHED = new Set(["completed", "failed", "interrupted"])

function Progress({ item }: { item: BatchItem }) {
  if (FINISHED.has(item.status)) {
    return (
      <span className="flex flex-wrap items-center gap-1.5">
        <StatusBadge status={item.invoice.status} />
        <SourceBadge source={item.invoice.extraction_source} model={item.invoice.extraction_model} />
      </span>
    )
  }
  if (item.status === "queued") {
    return (
      <Pill icon={Clock3}>
        In the queue
      </Pill>
    )
  }
  const waiting = item.latest_kind === "queue"
  const reading = item.current_stage === "field_extraction" && item.latest_kind === "attempt"
  return (
    <span className="flex min-w-0 items-center gap-1.5 text-xs">
      <Pill tone={waiting ? "warning" : "info"} icon={waiting ? Clock3 : reading ? Sparkles : Loader2} spin={!waiting && !reading}>
        {waiting ? "Waiting for AI" : SHORT_LABELS[item.current_stage ?? ""] ?? "Starting"}
      </Pill>
    </span>
  )
}

/**
 * Several invoices processing at once. The worker runs two at a time and the AI calls
 * queue for capacity, so this shows each one's true position, refreshed every second.
 */
export function BatchBoard({ runIds }: { runIds: string[] }) {
  const { data } = useQuery({
    queryKey: ["batch", runIds],
    queryFn: () => api.batch(runIds),
    refetchInterval: (query) => (query.state.data?.items.every((item) => FINISHED.has(item.status)) ? false : 1000),
  })
  const items = data?.items ?? []
  const done = items.filter((item) => FINISHED.has(item.status)).length
  const counts = {
    approved: items.filter((item) => item.invoice.status === "APPROVED").length,
    review: items.filter((item) => item.invoice.status === "NEEDS_REVIEW").length,
    rejected: items.filter((item) => item.invoice.status === "REJECTED").length,
  }
  const share = runIds.length ? Math.round((done / runIds.length) * 100) : 0

  return (
    <Card>
      <CardHeader
        title={done === runIds.length && runIds.length > 0 ? "Batch complete" : "Processing the batch"}
        subtitle={`${done} of ${runIds.length} decided · ${counts.approved} approved, ${counts.review} to review, ${counts.rejected} rejected`}
        actions={
          <Link to="/inbox" className="inline-flex items-center gap-1 text-xs font-medium text-blue hover:underline">
            Open the inbox
            <ArrowRight className="size-3" aria-hidden />
          </Link>
        }
      />
      <div className="mx-4 mb-2 h-1.5 overflow-hidden rounded-full bg-sunken" aria-hidden>
        <motion.div className="h-full rounded-full bg-success" animate={{ width: `${share}%` }} transition={{ duration: 0.3 }} />
      </div>
      <ul className="divide-y divide-line border-t" aria-live="polite">
        {items.map((item) => (
          <li key={item.run_id}>
            <Link
              to={`/runs/${item.run_id}`}
              className="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-sunken/50"
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-ink">{item.invoice.file_name}</span>
                <span className={cn("block truncate text-xs", FINISHED.has(item.status) ? "text-ink-3" : "text-ink-2")}>
                  {FINISHED.has(item.status)
                    ? [item.invoice.vendor_name, money(item.invoice.total_amount, item.invoice.currency)]
                        .filter((part) => part && part !== "—")
                        .join(" · ") || "Not readable"
                    : (item.latest_message ?? "Waiting to start")}
                </span>
              </span>
              <Progress item={item} />
            </Link>
          </li>
        ))}
        {items.length === 0 && (
          <li className="flex items-center gap-2 px-4 py-3 text-sm text-ink-3">
            <Cpu className="size-4" aria-hidden />
            Starting
          </li>
        )}
      </ul>
    </Card>
  )
}
