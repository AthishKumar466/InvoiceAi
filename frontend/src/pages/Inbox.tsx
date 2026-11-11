import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { FileStack, Search, X } from "lucide-react"
import { useEffect, useState } from "react"
import { Link, useNavigate, useSearchParams } from "react-router-dom"
import {
  Card,
  EmptyState,
  ErrorState,
  PageHeader,
  Pagination,
  SegmentedControl,
  SortHead,
  TableSkeleton,
} from "@/components/shared/primitives"
import { OriginBadge, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { dateShort, dateTime, money } from "@/lib/format"
import { cn } from "@/lib/utils"

const STATUS_FILTERS = [
  { value: "all", label: "All" },
  { value: "NEEDS_REVIEW", label: "Needs review" },
  { value: "APPROVED", label: "Approved" },
  { value: "REJECTED", label: "Rejected" },
]
const ANY = "any"

export default function InboxPage() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const [text, setText] = useState(params.get("q") ?? "")

  const filters = {
    q: params.get("q") ?? undefined,
    status: params.get("status") ?? undefined,
    source: params.get("source") ?? undefined,
    vendor_id: params.get("vendor") ?? undefined,
    currency: params.get("currency") ?? undefined,
    sort: params.get("sort") ?? "submitted_at",
    direction: (params.get("direction") as "asc" | "desc") ?? "desc",
    page: Number(params.get("page") ?? 1),
    page_size: 15,
  }

  const update = (changes: Record<string, string | null>, keepPage = false) => {
    // Built from the live address, not the last render's copy, so a second click that lands
    // before the page has re-rendered (sort, then next page) cannot undo the first.
    const next = new URLSearchParams(window.location.search)
    for (const [key, value] of Object.entries(changes)) {
      if (value === null || value === "") next.delete(key)
      else next.set(key, value)
    }
    if (!keepPage) next.delete("page")
    setParams(next, { replace: true })
  }

  useEffect(() => setText(params.get("q") ?? ""), [params])

  useEffect(() => {
    const timer = setTimeout(() => {
      // Compared with the live address when the timer fires. A copy captured when it was set
      // could be stale, for example straight after Clear, and would reset the page someone
      // has just moved to.
      const current = new URLSearchParams(window.location.search).get("q") ?? ""
      if (text.trim() !== current) update({ q: text.trim() || null })
    }, 250)
    return () => clearTimeout(timer)
    // Only the typed text should trigger this.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["invoices", filters],
    queryFn: () => api.invoices(filters),
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.items.some((item) => item.status === "PROCESSING" || item.status === "RECEIVED") ? 2000 : false,
  })
  const { data: facets } = useQuery({ queryKey: ["invoices", "facets"], queryFn: api.facets, staleTime: 60_000 })

  const sortBy = (column: string) => {
    const same = filters.sort === column
    update({ sort: column, direction: same && filters.direction === "desc" ? "asc" : "desc" })
  }
  const sortProps = { sort: filters.sort, direction: filters.direction, onSort: sortBy }
  const filtered = !!(filters.q || filters.status || filters.source || filters.vendor_id || filters.currency)

  return (
    <>
      <PageHeader title="Invoice inbox" description="Every invoice received, with its current status." />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2.5">
          <div className="relative min-w-[200px] flex-1 sm:max-w-[280px]">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-4" aria-hidden />
            <Input
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="Number, vendor, PO or file name"
              aria-label="Search this list"
              className="h-8 pl-8 shadow-none"
            />
          </div>
          <SegmentedControl
            label="Status"
            options={STATUS_FILTERS}
            value={filters.status ?? "all"}
            onChange={(value) => update({ status: value === "all" ? null : value })}
          />
          <Select value={filters.vendor_id ?? ANY} onValueChange={(value) => update({ vendor: value === ANY ? null : value })}>
            <SelectTrigger size="sm" className="h-8 w-[150px] shadow-none" aria-label="Vendor">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>All vendors</SelectItem>
              {facets?.vendors.map((vendor) => (
                <SelectItem key={vendor.id} value={vendor.id}>
                  {vendor.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={filters.currency ?? ANY} onValueChange={(value) => update({ currency: value === ANY ? null : value })}>
            <SelectTrigger size="sm" className="h-8 w-[136px] shadow-none" aria-label="Currency">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>All currencies</SelectItem>
              {facets?.currencies.map((currency) => (
                <SelectItem key={currency} value={currency}>
                  {currency}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={filters.source ?? ANY} onValueChange={(value) => update({ source: value === ANY ? null : value })}>
            <SelectTrigger size="sm" className="h-8 w-[126px] shadow-none" aria-label="Origin">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ANY}>All origins</SelectItem>
              <SelectItem value="seed">Demo seed</SelectItem>
              <SelectItem value="upload">Live uploads</SelectItem>
            </SelectContent>
          </Select>
          {filtered && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setText("")
                setParams({}, { replace: true })
              }}
            >
              <X />
              Clear
            </Button>
          )}
        </div>

        {isLoading && <TableSkeleton rows={10} columns={7} />}
        {isError && <ErrorState message={error.message} onRetry={() => refetch()} />}
        {data && data.items.length === 0 && (
          <EmptyState
            icon={FileStack}
            title={filtered ? "No invoices match these filters" : "No invoices yet"}
            description={filtered ? "Try a wider search." : "Upload an invoice to get started."}
          />
        )}
        {data && data.items.length > 0 && (
          <div className={cn("transition-opacity duration-150", isPlaceholderData && "opacity-60")}>
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <SortHead label="Invoice" column="invoice_number" {...sortProps} />
                  <SortHead label="Vendor" column="vendor" className="hidden sm:table-cell" {...sortProps} />
                  <SortHead label="Invoice date" column="invoice_date" className="hidden md:table-cell" {...sortProps} />
                  <SortHead label="Due date" column="due_date" className="hidden xl:table-cell" {...sortProps} />
                  <SortHead label="PO reference" column="po_reference" className="hidden lg:table-cell" {...sortProps} />
                  <SortHead label="Currency" column="currency" className="hidden xl:table-cell" {...sortProps} />
                  <SortHead label="Total" column="total_amount" align="right" {...sortProps} />
                  <SortHead label="Status" column="status" {...sortProps} />
                  <SortHead label="Submitted" column="submitted_at" className="hidden 2xl:table-cell" {...sortProps} />
                  <TableHead className="hidden lg:table-cell">Origin</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((invoice) => (
                  <TableRow
                    key={invoice.id}
                    className="cursor-pointer"
                    onClick={() => navigate(`/invoices/${invoice.id}`)}
                  >
                    <TableCell className="font-medium">
                      <Link
                        to={`/invoices/${invoice.id}`}
                        onClick={(event) => event.stopPropagation()}
                        className="rounded-sm text-ink hover:text-blue"
                      >
                        {invoice.invoice_number ?? <span className="font-normal text-ink-3 italic">Not readable</span>}
                      </Link>
                      {/* On a phone the vendor sits here, so Total and Status stay on screen. */}
                      <p className="max-w-[150px] truncate text-xs font-normal text-ink-3 sm:hidden">
                        {invoice.vendor_name ?? "Unidentified"}
                      </p>
                    </TableCell>
                    <TableCell
                      className="hidden max-w-[220px] truncate text-ink-2 sm:table-cell"
                      title={invoice.vendor_name ?? undefined}
                    >
                      {invoice.vendor_name ?? <span className="text-ink-3 italic">Unidentified</span>}
                    </TableCell>
                    <TableCell className="tnum hidden text-ink-2 md:table-cell">{dateShort(invoice.invoice_date)}</TableCell>
                    <TableCell className="tnum hidden text-ink-2 xl:table-cell">{dateShort(invoice.due_date)}</TableCell>
                    <TableCell className="hidden text-ink-2 lg:table-cell">{invoice.po_reference ?? "—"}</TableCell>
                    <TableCell className="hidden text-ink-2 xl:table-cell">{invoice.currency ?? "—"}</TableCell>
                    <TableCell className="tnum text-right text-ink">{money(invoice.total_amount, invoice.currency)}</TableCell>
                    <TableCell>
                      <StatusBadge status={invoice.status} />
                    </TableCell>
                    <TableCell className="tnum hidden text-ink-3 2xl:table-cell">{dateTime(invoice.submitted_at)}</TableCell>
                    <TableCell className="hidden lg:table-cell">
                      <OriginBadge source={invoice.source} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Pagination
              page={data.page}
              pageSize={data.page_size}
              total={data.total}
              onPage={(page) => update({ page: String(page) }, true)}
            />
          </div>
        )}
      </Card>
    </>
  )
}
