import { keepPreviousData, useQuery } from "@tanstack/react-query"
import {
  CheckCircle2,
  ClipboardList,
  FileCheck2,
  FileSearch,
  FileUp,
  Gavel,
  type LucideIcon,
  PencilLine,
  Search,
  ShieldAlert,
  ShieldCheck,
  Table2,
  UserCheck,
} from "lucide-react"
import { useState } from "react"
import { Link } from "react-router-dom"
import { Card, EmptyState, ErrorState, PageHeader, Pagination, TableSkeleton } from "@/components/shared/primitives"
import { Pill } from "@/components/shared/status"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api } from "@/lib/api"
import { clock, dateShort } from "@/lib/format"
import type { AuditEvent } from "@/lib/types"
import { cn } from "@/lib/utils"

const ICONS: Record<string, LucideIcon> = {
  invoice: FileUp,
  extraction: FileSearch,
  vendor: UserCheck,
  po: FileCheck2,
  duplicate: ShieldAlert,
  validation: CheckCircle2,
  decision: Gavel,
  review: PencilLine,
  exception: ShieldCheck,
  procurement: Table2,
}

const TYPE_LABELS: Record<string, string> = {
  invoice: "Uploads",
  extraction: "Extraction",
  vendor: "Vendor matching",
  po: "PO matching",
  duplicate: "Duplicate checks",
  validation: "Validation",
  decision: "Decisions",
  review: "Reviews and overrides",
  exception: "Exceptions",
  procurement: "Procurement data",
  processing: "Processing",
  demo: "Demo environment",
}

const ANY = "any"

function groupByDay(events: AuditEvent[]) {
  const groups: { day: string; events: AuditEvent[] }[] = []
  for (const event of events) {
    const day = dateShort(event.created_at)
    const last = groups[groups.length - 1]
    if (last?.day === day) last.events.push(event)
    else groups.push({ day, events: [event] })
  }
  return groups
}

export default function AuditPage() {
  const [q, setQ] = useState("")
  const [type, setType] = useState(ANY)
  const [page, setPage] = useState(1)

  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["audit", q, type, page],
    queryFn: () => api.audit({ q, event_type: type === ANY ? undefined : type, page, page_size: 30 }),
    placeholderData: keepPreviousData,
  })
  const { data: chain } = useQuery({ queryKey: ["audit", "verify"], queryFn: api.auditVerify })

  return (
    <>
      <PageHeader
        title="Audit trail"
        description="An append-only record of every action, by the system or a person."
        actions={
          chain &&
          (chain.valid ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <span tabIndex={0}>
                  <Pill tone="success" icon={ShieldCheck}>
                    Hash chain intact: {chain.entries} entries
                  </Pill>
                </span>
              </TooltipTrigger>
              <TooltipContent className="max-w-[260px]">
                Each entry stores the hash of the one before it, so a later edit to any record would break the chain.
              </TooltipContent>
            </Tooltip>
          ) : (
            <Pill tone="danger" icon={ShieldAlert}>
              Hash chain broken at entry {chain.broken_at}
            </Pill>
          ))
        }
      />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2.5">
          <div className="relative min-w-[200px] flex-1 sm:max-w-[280px]">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-4" aria-hidden />
            <Input
              value={q}
              onChange={(event) => {
                setQ(event.target.value)
                setPage(1)
              }}
              placeholder="Search events"
              aria-label="Search events"
              className="h-8 pl-8 shadow-none"
            />
          </div>
          <Select
            value={type}
            onValueChange={(value) => {
              setType(value)
              setPage(1)
            }}
          >
            <SelectTrigger size="sm" className="h-8 w-[190px] shadow-none" aria-label="Event type">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>All event types</SelectItem>
              {data?.types.map((item) => (
                <SelectItem key={item} value={item}>
                  {TYPE_LABELS[item] ?? item}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {isLoading && <TableSkeleton rows={10} columns={4} />}
        {isError && <ErrorState message={error.message} onRetry={() => refetch()} />}
        {data && data.items.length === 0 && <EmptyState icon={ClipboardList} title="No events match" />}
        {data && data.items.length > 0 && (
          <div className={cn("transition-opacity duration-150", isPlaceholderData && "opacity-60")}>
            {groupByDay(data.items).map((group) => (
              <section key={group.day}>
                <h2 className="sticky top-[52px] z-10 border-b bg-surface-muted px-4 py-1 text-xs font-medium text-ink-3">{group.day}</h2>
                <ol>
                  {group.events.map((event) => {
                    const Icon = ICONS[event.event_type.split(".")[0]] ?? ClipboardList
                    const human = event.actor !== "system"
                    return (
                      <li key={event.id} className="flex gap-3 border-b border-line px-4 py-2 transition-colors last:border-0 hover:bg-surface-muted">
                        <span
                          className={cn(
                            "mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-md",
                            human ? "bg-blue-soft text-blue" : "bg-sunken text-ink-3",
                          )}
                        >
                          <Icon className="size-3.5" aria-hidden />
                        </span>
                        <div className="min-w-0 flex-1">
                          <p className="text-sm text-ink">{event.summary}</p>
                          <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-ink-3">
                            <span className={cn(human && "font-medium text-ink-2")}>{event.actor}</span>·
                            <span className="tnum">{clock(event.created_at)}</span>
                            {event.invoice_id && event.invoice_label && (
                              <>
                                ·
                                <Link to={`/invoices/${event.invoice_id}`} className="font-medium text-blue hover:text-blue-hover">
                                  {event.invoice_label}
                                </Link>
                              </>
                            )}
                          </p>
                        </div>
                        <span className="hidden shrink-0 font-mono text-2xs text-ink-4 md:block" title={event.entry_hash}>
                          {event.entry_hash.slice(0, 10)}
                        </span>
                      </li>
                    )
                  })}
                </ol>
              </section>
            ))}
            <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </div>
        )}
      </Card>
    </>
  )
}
