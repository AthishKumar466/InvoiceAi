import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Clock3,
  MessageSquarePlus,
  MoreHorizontal,
  PencilLine,
  RefreshCw,
  RotateCw,
  ScrollText,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react"
import { motion } from "motion/react"
import { useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { toast } from "sonner"
import { ChecksList } from "@/components/invoice/ChecksList"
import { ExtractedDetails } from "@/components/invoice/InvoiceFields"
import { PdfViewer, type Highlight } from "@/components/invoice/PdfViewer"
import { PoComparisonPanel } from "@/components/invoice/PoComparison"
import { CorrectionSheet, DecideDialog } from "@/components/invoice/ReviewDialogs"
import { Card, CardHeader, EmptyState, ErrorState, Skeleton } from "@/components/shared/primitives"
import { OriginBadge, OutcomeIcon, Pill, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Label } from "@/components/ui/label"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { useReviewer } from "@/hooks/useReviewer"
import { api } from "@/lib/api"
import { dateTime, duration, money, withoutOutcome } from "@/lib/format"
import type { InvoiceDetail } from "@/lib/types"
import { cn } from "@/lib/utils"

const PANEL = {
  APPROVED: { box: "border-success-line bg-success-soft", icon: CheckCircle2, iconClass: "text-success", title: "Approved for payment processing" },
  NEEDS_REVIEW: { box: "border-warning-line bg-warning-soft", icon: AlertTriangle, iconClass: "text-warning", title: "Needs review" },
  REJECTED: { box: "border-danger-line bg-danger-soft", icon: XCircle, iconClass: "text-danger", title: "Rejected" },
}

function DecisionPanel({
  invoice,
  onCorrect,
  onDecide,
}: {
  invoice: InvoiceDetail
  onCorrect: () => void
  onDecide: (action: "approve" | "reject") => void
}) {
  const decision = invoice.decision
  if (!decision) return null
  const style = PANEL[decision.outcome]
  const blocking = decision.reasons.filter((reason) => reason.outcome === "review" || reason.outcome === "reject")
  const notes = decision.reasons.filter((reason) => reason.outcome === "info")
  const reviewable = invoice.status === "NEEDS_REVIEW"
  // When the reasons are listed below, repeating the first one here adds nothing.
  const listed = blocking.length > 0 && decision.decided_by === "system" && !invoice.review_state
  const title = invoice.review_state === "ready_for_approval" ? "Ready for your approval" : style.title

  return (
    <motion.section
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      className={cn("rounded-lg border p-4", style.box)}
    >
      <div className="flex items-start gap-3">
        <style.icon className={cn("mt-0.5 size-5 shrink-0", style.iconClass)} aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 className="text-lg font-semibold text-ink">{title}</h2>
          <p className="text-sm text-ink-2">
            {listed
              ? `${blocking.length} check${blocking.length === 1 ? "" : "s"} flagged by the rules engine.`
              : withoutOutcome(decision.summary)}
          </p>
          <p className="mt-1 text-xs text-ink-3">
            {decision.decided_by === "system" ? "Decided by the rules engine" : `Decided by ${decision.decided_by}`} ·{" "}
            {dateTime(decision.created_at)} · {decision.rules_executed} checks run
            {invoice.processing_ms !== null && ` · ${duration(invoice.processing_ms)}`}
          </p>
        </div>
      </div>

      {(blocking.length > 0 || notes.length > 0) && decision.decided_by === "system" && (
        <ul className="mt-3 space-y-1.5 rounded-md bg-surface/70 p-2.5">
          {[...blocking, ...notes].map((reason) => (
            <li key={reason.code} className="flex gap-2 text-sm">
              <OutcomeIcon outcome={reason.outcome} className="mt-0.5" />
              <span className="min-w-0 text-ink-2">
                <span className="font-medium text-ink">{reason.name}.</span> {reason.message}
              </span>
            </li>
          ))}
        </ul>
      )}

      {reviewable && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" className="bg-surface" onClick={onCorrect}>
            <PencilLine />
            Correct data
          </Button>
          <div className="ml-auto flex gap-2">
            <Button variant="outline" size="sm" className="bg-surface" onClick={() => onDecide("reject")}>
              <X />
              Reject
            </Button>
            <Button size="sm" onClick={() => onDecide("approve")}>
              <Check />
              Approve
            </Button>
          </div>
        </div>
      )}
    </motion.section>
  )
}

function History({ invoice }: { invoice: InvoiceDetail }) {
  const { data, isLoading } = useQuery({
    queryKey: ["invoice", invoice.id, "audit", invoice.decision?.id, invoice.reviews.length],
    queryFn: () => api.invoiceAudit(invoice.id),
  })
  return (
    <div className="space-y-3">
      <Card>
        <CardHeader title="Decision history" subtitle="The latest decision is at the top" />
        <ul className="divide-y divide-line border-t">
          {invoice.decision_history.map((item) => (
            <li key={item.id} className="px-4 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={item.outcome} />
                {!item.is_current && <span className="text-xs text-ink-4">Superseded</span>}
                <span className="ml-auto text-xs text-ink-3">
                  {item.decided_by === "system" ? "Rules engine" : item.decided_by} · {dateTime(item.created_at)}
                </span>
              </div>
              <p className="mt-1 text-sm text-ink-2">{item.summary}</p>
            </li>
          ))}
        </ul>
      </Card>
      <Card>
        <CardHeader title="Audit events" subtitle="Append-only, in the order they happened" />
        {isLoading && (
          <div className="space-y-2 p-4">
            <Skeleton />
            <Skeleton className="w-4/5" />
          </div>
        )}
        <ol className="border-t">
          {data?.events.map((event) => (
            <li key={event.id} className="flex gap-3 border-b border-line px-4 py-2 last:border-0">
              <ScrollText className="mt-0.5 size-3.5 shrink-0 text-ink-4" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="text-sm text-ink">{event.summary}</p>
                <p className="text-xs text-ink-3">
                  {event.actor} · {dateTime(event.created_at)}
                </p>
              </div>
            </li>
          ))}
        </ol>
      </Card>
      {invoice.runs.length > 0 && (
        <Card>
          <CardHeader title="Processing runs" />
          <ul className="divide-y divide-line border-t">
            {invoice.runs.map((run) => (
              <li key={run.id}>
                <Link
                  to={`/runs/${run.id}`}
                  className="flex items-center justify-between gap-3 px-4 py-2 text-sm transition-colors hover:bg-surface-muted"
                >
                  <span className="text-ink-2 capitalize">{run.kind}</span>
                  <span className="text-xs text-ink-3">
                    {run.status} · {dateTime(run.started_at)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  )
}

function CommentDialog({ invoice, open, onClose }: { invoice: InvoiceDetail; open: boolean; onClose: () => void }) {
  const [text, setText] = useState("")
  const queryClient = useQueryClient()
  const mutation = useMutation({
    mutationFn: () => api.comment(invoice.id, text.trim()),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["invoice", invoice.id] })
      toast.success("Comment added")
      setText("")
      onClose()
    },
    onError: (failure) => toast.error("Could not add the comment", { description: failure.message }),
  })
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Add a comment</DialogTitle>
          <DialogDescription>Comments are recorded in the audit trail.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-1.5">
          <Label htmlFor="comment-text">Comment</Label>
          <Textarea id="comment-text" rows={3} value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!text.trim() || mutation.isPending} onClick={() => mutation.mutate()}>
            Add comment
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default function InvoiceDetailPage() {
  const { invoiceId = "" } = useParams()
  const navigate = useNavigate()
  const { ensureReviewer } = useReviewer()
  const [highlight, setHighlight] = useState<Highlight | null>(null)
  const [correcting, setCorrecting] = useState(false)
  const [commenting, setCommenting] = useState(false)
  const [deciding, setDeciding] = useState<"approve" | "reject" | null>(null)

  const { data: invoice, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["invoice", invoiceId],
    queryFn: () => api.invoice(invoiceId),
    refetchInterval: (query) => (query.state.data?.status === "PROCESSING" ? 1500 : false),
  })

  const reprocess = useMutation({
    mutationFn: (force: boolean) => api.reprocess(invoiceId, force),
    onSuccess: ({ run_id }) => navigate(`/runs/${run_id}`, { state: { replay: true } }),
    onError: (failure) => toast.error("Could not reprocess", { description: failure.message }),
  })

  const asReviewer = (action: () => void) => async () => {
    if (await ensureReviewer()) action()
  }

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2" aria-busy="true" aria-label="Loading invoice">
        <Skeleton className="h-[620px] rounded-lg" />
        <div className="space-y-3">
          <Skeleton className="h-32 rounded-lg" />
          <Skeleton className="h-64 rounded-lg" />
        </div>
      </div>
    )
  }
  if (isError || !invoice) {
    return (
      <Card>
        <ErrorState message={error?.message ?? "This invoice could not be found."} onRetry={() => refetch()} />
      </Card>
    )
  }

  const flaggedChecks = invoice.validation.filter((rule) => rule.outcome === "review" || rule.outcome === "reject").length
  const stuck = invoice.status === "FAILED"

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button variant="ghost" size="icon-sm" aria-label="Back to the inbox" asChild>
          <Link to="/inbox">
            <ArrowLeft />
          </Link>
        </Button>
        <div className="min-w-0">
          <h1 className="truncate text-xl font-semibold text-ink">{invoice.invoice_number ?? "Invoice number not readable"}</h1>
          <p className="truncate text-sm text-ink-3">
            {invoice.vendor_name ?? "Unidentified vendor"}
            {invoice.total_amount && <> · {money(invoice.total_amount, invoice.currency)}</>}
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <OriginBadge source={invoice.source} />
          <StatusBadge status={invoice.status} />
          {invoice.vendor_verified && (
            <Pill tone="success" icon={ShieldCheck}>
              Vendor verified
            </Pill>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="icon-sm" aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => void asReviewer(() => setCommenting(true))()}>
                <MessageSquarePlus />
                Add a comment
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => void asReviewer(() => reprocess.mutate(false))()}>
                <RefreshCw />
                Reprocess
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => void asReviewer(() => reprocess.mutate(true))()}>
                <RotateCw />
                Reprocess, ignoring the cache
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="h-[62vh] min-h-[420px] xl:sticky xl:top-[68px] xl:h-[calc(100svh-84px)]">
          <PdfViewer invoiceId={invoice.id} pageCount={invoice.page_count ?? 1} highlight={highlight} />
        </div>

        <div className="min-w-0 space-y-3" onMouseLeave={() => setHighlight(null)}>
          {invoice.status === "PROCESSING" && (
            <Card>
              <EmptyState icon={Clock3} title="Still processing" description="This page will update when it finishes." className="py-6" />
            </Card>
          )}
          {stuck && (
            <Card className="border-danger-line">
              <EmptyState
                icon={AlertTriangle}
                title="Processing did not finish"
                description="No decision was made for this invoice."
                action={
                  <Button size="sm" onClick={() => void asReviewer(() => reprocess.mutate(false))()}>
                    <RotateCw />
                    Process again
                  </Button>
                }
                className="py-6"
              />
            </Card>
          )}
          <DecisionPanel
            invoice={invoice}
            onCorrect={() => void asReviewer(() => setCorrecting(true))()}
            onDecide={(action) => void asReviewer(() => setDeciding(action))()}
          />
          <Tabs defaultValue={flaggedChecks && invoice.po_comparison ? "po" : "details"} className="gap-3">
            <TabsList>
              <TabsTrigger value="details">Details</TabsTrigger>
              <TabsTrigger value="po">PO comparison</TabsTrigger>
              <TabsTrigger value="checks">
                Checks
                {flaggedChecks > 0 && (
                  <span className="tnum ml-1 rounded-sm bg-warning-soft px-1 text-2xs font-medium text-warning-ink">
                    {flaggedChecks}
                  </span>
                )}
              </TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
            <TabsContent value="details">
              <ExtractedDetails invoice={invoice} highlight={highlight} onHighlight={setHighlight} />
            </TabsContent>
            <TabsContent value="po">
              <PoComparisonPanel invoice={invoice} />
            </TabsContent>
            <TabsContent value="checks">
              <ChecksList rules={invoice.validation} />
            </TabsContent>
            <TabsContent value="history">
              <History invoice={invoice} />
            </TabsContent>
          </Tabs>
        </div>
      </div>

      <CorrectionSheet invoice={invoice} open={correcting} onClose={() => setCorrecting(false)} />
      <DecideDialog invoice={invoice} action={deciding} onClose={() => setDeciding(null)} />
      <CommentDialog invoice={invoice} open={commenting} onClose={() => setCommenting(false)} />
    </>
  )
}
