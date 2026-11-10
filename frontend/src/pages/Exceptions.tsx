import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertOctagon, AlertTriangle, ArrowRight, CheckCircle2, ShieldCheck } from "lucide-react"
import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { toast } from "sonner"
import { Card, EmptyState, ErrorState, PageHeader, Pagination, SegmentedControl, TableSkeleton } from "@/components/shared/primitives"
import { OriginBadge, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useReviewer } from "@/hooks/useReviewer"
import { api } from "@/lib/api"
import { dateTime, money, relative } from "@/lib/format"
import type { ExceptionItem } from "@/lib/types"
import { cn } from "@/lib/utils"

function ResolveDialog({ item, onClose }: { item: ExceptionItem | null; onClose: () => void }) {
  const [note, setNote] = useState("")
  const queryClient = useQueryClient()
  useEffect(() => setNote(""), [item])
  const mutation = useMutation({
    mutationFn: () => api.resolveException(item!.id, note.trim()),
    onSuccess: () => {
      for (const key of ["exceptions", "exception-count", "overview", "audit", "invoice"]) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
      toast.success("Exception resolved")
      onClose()
    },
  })
  return (
    <Dialog open={item !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Resolve this exception?</DialogTitle>
          <DialogDescription>{item?.detail}</DialogDescription>
        </DialogHeader>
        {item?.invoice_status === "NEEDS_REVIEW" && (
          <p className="rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-sm text-warning-ink">
            This records your note only. The invoice still needs an approve or reject decision.
          </p>
        )}
        <div className="grid gap-1.5">
          <Label htmlFor="resolve-note">Resolution note</Label>
          <Textarea id="resolve-note" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        {mutation.error && <p className="text-sm text-danger-ink">{mutation.error.message}</p>}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!note.trim() || mutation.isPending} onClick={() => mutation.mutate()}>
            Resolve
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Row({ item, onResolve }: { item: ExceptionItem; onResolve: (item: ExceptionItem) => void }) {
  const critical = item.severity === "critical"
  const Icon = item.status === "resolved" ? CheckCircle2 : critical ? AlertOctagon : AlertTriangle
  return (
    <li className="flex flex-col gap-2 px-4 py-3 transition-colors hover:bg-surface-muted sm:flex-row sm:items-start">
      <Icon
        className={cn(
          "mt-0.5 hidden size-4 shrink-0 sm:block",
          item.status === "resolved" ? "text-success" : critical ? "text-danger" : "text-warning",
        )}
        aria-hidden
      />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <p className="text-sm font-semibold text-ink">{item.title}</p>
          <span className="font-mono text-2xs text-ink-4">{item.rule_code}</span>
        </div>
        <p className="mt-0.5 text-sm text-ink-2">{item.detail}</p>
        <p className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-ink-3">
          <span className="font-medium text-ink-2">{item.invoice_number ?? "Number not readable"}</span>·
          <span>{item.vendor_name ?? "Unidentified vendor"}</span>·
          <span className="tnum">{money(item.total_amount, item.currency)}</span>·<span>{relative(item.created_at)}</span>
        </p>
        {item.status === "resolved" && (
          <p className="mt-1 text-xs text-success-ink">
            Resolved by {item.resolved_by} on {dateTime(item.resolved_at)}: {item.resolution}
          </p>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-1.5 self-start">
        <OriginBadge source={item.source} />
        <StatusBadge status={item.invoice_status} />
        {item.status === "open" && (
          <Button variant="ghost" size="sm" onClick={() => onResolve(item)}>
            Resolve
          </Button>
        )}
        <Button variant="outline" size="sm" asChild>
          <Link to={`/invoices/${item.invoice_id}`}>
            Open
            <ArrowRight />
          </Link>
        </Button>
      </div>
    </li>
  )
}

export default function ExceptionsPage() {
  const [params, setParams] = useSearchParams()
  const { ensureReviewer } = useReviewer()
  const [resolving, setResolving] = useState<ExceptionItem | null>(null)
  const status = params.get("status") ?? "open"
  const type = params.get("type") ?? undefined
  const page = Number(params.get("page") ?? 1)

  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["exceptions", status, type, page],
    queryFn: () => api.exceptions({ status, exception_type: type, page, page_size: 15 }),
    placeholderData: keepPreviousData,
  })

  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) next.delete(key)
      else next.set(key, value)
    }
    if (!("page" in changes)) next.delete("page")
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader
        title="Exceptions"
        description="Everything the rules could not clear on their own."
        actions={
          <SegmentedControl
            label="Exception status"
            value={status}
            onChange={(value) => set({ status: value })}
            options={[
              { value: "open", label: "Open" },
              { value: "resolved", label: "Resolved" },
              { value: "all", label: "All" },
            ]}
          />
        }
      />
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Filter by type">
        <button
          type="button"
          onClick={() => set({ type: null })}
          className={cn(
            "h-7 rounded-md border px-2.5 text-xs font-medium transition-colors",
            !type ? "border-blue-line bg-blue-soft text-blue-ink" : "bg-surface text-ink-2 hover:border-line-strong",
          )}
        >
          All types
        </button>
        {data?.types.map((item) => (
          <button
            key={item.type}
            type="button"
            onClick={() => set({ type: item.type })}
            className={cn(
              "flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium transition-colors",
              type === item.type ? "border-blue-line bg-blue-soft text-blue-ink" : "bg-surface text-ink-2 hover:border-line-strong",
            )}
          >
            {item.label}
            <span className={cn("tnum", item.open ? "text-ink" : "text-ink-4")}>{item.open}</span>
          </button>
        ))}
      </div>
      <Card>
        {isLoading && <TableSkeleton rows={7} columns={4} />}
        {isError && <ErrorState message={error.message} onRetry={() => refetch()} />}
        {data && data.items.length === 0 && (
          <EmptyState icon={ShieldCheck} title="Nothing here" description="No exceptions match this view." />
        )}
        {data && data.items.length > 0 && (
          <div className={cn("transition-opacity duration-150", isPlaceholderData && "opacity-60")}>
            <ul className="divide-y divide-line">
              {data.items.map((item) => (
                <Row key={item.id} item={item} onResolve={async (row) => (await ensureReviewer()) && setResolving(row)} />
              ))}
            </ul>
            <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={(next) => set({ page: String(next) })} />
          </div>
        )}
      </Card>
      <ResolveDialog item={resolving} onClose={() => setResolving(null)} />
    </>
  )
}
