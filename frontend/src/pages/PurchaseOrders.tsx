import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { Search, ShoppingCart } from "lucide-react"
import { useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { Card, EmptyState, ErrorState, Meter, PageHeader, SegmentedControl, TableSkeleton } from "@/components/shared/primitives"
import { PoStatus } from "@/components/shared/status"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { dateShort, money } from "@/lib/format"
import { cn } from "@/lib/utils"

export default function PurchaseOrdersPage() {
  const navigate = useNavigate()
  const [q, setQ] = useState("")
  const [status, setStatus] = useState("all")
  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["purchase-orders", q, status],
    queryFn: () => api.purchaseOrders({ q, status: status === "all" ? undefined : status, page_size: 100 }),
    placeholderData: keepPreviousData,
  })
  const today = new Date().toISOString().slice(0, 10)

  return (
    <>
      <PageHeader title="Purchase orders" description="Approved values, tolerances and what each PO has left." />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2.5">
          <div className="relative min-w-[200px] flex-1 sm:max-w-[280px]">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-4" aria-hidden />
            <Input
              value={q}
              onChange={(event) => setQ(event.target.value)}
              placeholder="PO number, vendor or description"
              aria-label="Search purchase orders"
              className="h-8 pl-8 shadow-none"
            />
          </div>
          <SegmentedControl
            label="PO status"
            value={status}
            onChange={setStatus}
            options={[
              { value: "all", label: "All" },
              { value: "approved", label: "Approved" },
              { value: "cancelled", label: "Cancelled" },
            ]}
          />
        </div>
        {isLoading && <TableSkeleton rows={10} columns={6} />}
        {isError && <ErrorState message={error.message} onRetry={() => refetch()} />}
        {data && data.items.length === 0 && <EmptyState icon={ShoppingCart} title="No purchase orders match" />}
        {data && data.items.length > 0 && (
          <div className={cn("transition-opacity duration-150", isPlaceholderData && "opacity-60")}>
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>PO number</TableHead>
                  <TableHead>Vendor</TableHead>
                  <TableHead className="hidden xl:table-cell">PO date</TableHead>
                  <TableHead className="hidden lg:table-cell">Valid until</TableHead>
                  <TableHead className="text-right">Approved</TableHead>
                  <TableHead className="hidden w-[170px] md:table-cell">Consumed</TableHead>
                  <TableHead className="hidden text-right lg:table-cell">Remaining</TableHead>
                  <TableHead>Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((po) => {
                  const consumed = Number(po.consumed_amount)
                  const approved = Number(po.approved_amount)
                  return (
                    <TableRow key={po.id} className="cursor-pointer" onClick={() => navigate(`/purchase-orders/${po.id}`)}>
                      <TableCell className="font-medium">
                        <Link
                          to={`/purchase-orders/${po.id}`}
                          onClick={(event) => event.stopPropagation()}
                          className="rounded-sm text-ink hover:text-blue"
                        >
                          {po.po_number}
                        </Link>
                      </TableCell>
                      <TableCell className="max-w-[220px] truncate text-ink-2">{po.vendor_name}</TableCell>
                      <TableCell className="tnum hidden text-ink-2 xl:table-cell">{dateShort(po.po_date)}</TableCell>
                      <TableCell className="tnum hidden text-ink-2 lg:table-cell">{dateShort(po.valid_until)}</TableCell>
                      <TableCell className="tnum text-right">{money(po.approved_amount, po.currency)}</TableCell>
                      <TableCell className="hidden md:table-cell">
                        <div className="flex items-center gap-2">
                          <Meter value={consumed} max={approved} className="flex-1" tone={consumed >= approved ? "warning" : "blue"} />
                          <span className="tnum w-9 text-right text-xs text-ink-3">
                            {approved ? Math.round((consumed / approved) * 100) : 0}%
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="tnum hidden text-right text-ink-2 lg:table-cell">{money(po.remaining_amount, po.currency)}</TableCell>
                      <TableCell>
                        <PoStatus status={po.status} expired={po.valid_until < today} />
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </Card>
    </>
  )
}
