import { useQuery } from "@tanstack/react-query"
import { ArrowLeft } from "lucide-react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { Card, CardHeader, EmptyState, ErrorState, Meter, Skeleton } from "@/components/shared/primitives"
import { KpiCard } from "@/components/shared/KpiCard"
import { PoStatus, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { dateShort, money, quantity } from "@/lib/format"

export default function PurchaseOrderDetailPage() {
  const { poId = "" } = useParams()
  const navigate = useNavigate()
  const { data: po, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["purchase-order", poId],
    queryFn: () => api.purchaseOrder(poId),
  })

  if (isLoading) {
    return (
      <div aria-busy="true" aria-label="Loading purchase order">
        <Skeleton className="mb-5 h-7 w-56" />
        <Skeleton className="h-72 rounded-lg" />
      </div>
    )
  }
  if (isError || !po) {
    return (
      <Card>
        <ErrorState message={error?.message ?? "This purchase order could not be found."} onRetry={() => refetch()} />
      </Card>
    )
  }

  const today = new Date().toISOString().slice(0, 10)
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="icon-sm" aria-label="Back to purchase orders" asChild>
          <Link to="/purchase-orders">
            <ArrowLeft />
          </Link>
        </Button>
        <div className="min-w-0">
          <h1 className="text-xl font-semibold text-ink">{po.po_number}</h1>
          <p className="truncate text-sm text-ink-3">
            <Link to={`/vendors?vendor=${po.vendor_id}`} className="hover:text-blue">
              {po.vendor_name}
            </Link>
            {po.description && ` · ${po.description}`}
          </p>
        </div>
        <div className="ml-auto">
          <PoStatus status={po.status} expired={po.valid_until < today} />
        </div>
      </div>

      <div className="mb-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiCard index={0} label="Approved value" value={money(po.approved_amount, po.currency)} detail={`Tax ${po.tax_rate_pct}% is added on invoicing`} />
        <KpiCard index={1} label="Consumed" value={money(po.consumed_amount, po.currency)} detail="By approved invoices" />
        <KpiCard index={2} label="Remaining" value={money(po.remaining_amount, po.currency)} detail={`Tolerance ${po.tolerance_pct}%`} />
        <KpiCard
          index={3}
          label="Awaiting review"
          value={money(po.pending_review_value, po.currency)}
          detail="Not consumed until approved"
        />
      </div>

      <div className="space-y-3">
        <Card>
          <CardHeader title="Line items" subtitle={`Valid ${dateShort(po.po_date)} to ${dateShort(po.valid_until)}`} />
          <div className="border-t">
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>#</TableHead>
                  <TableHead>Item</TableHead>
                  <TableHead className="text-right">Unit price</TableHead>
                  <TableHead className="text-right">Ordered</TableHead>
                  <TableHead className="text-right">Billed</TableHead>
                  <TableHead className="text-right">Remaining</TableHead>
                  <TableHead className="hidden w-[130px] md:table-cell">Progress</TableHead>
                  <TableHead className="text-right">Line value</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {po.line_items.map((line) => {
                  const used = Number(line.consumed_quantity)
                  const total = Number(line.quantity)
                  return (
                    <TableRow key={line.id}>
                      <TableCell className="tnum text-ink-3">{line.line_no}</TableCell>
                      <TableCell className="max-w-[300px]">
                        <p className="truncate text-ink">{line.description}</p>
                        {line.sku && <p className="font-mono text-2xs text-ink-3">{line.sku}</p>}
                      </TableCell>
                      <TableCell className="tnum text-right">{money(line.unit_price, po.currency)}</TableCell>
                      <TableCell className="tnum text-right">{quantity(line.quantity)}</TableCell>
                      <TableCell className="tnum text-right">{quantity(line.consumed_quantity)}</TableCell>
                      <TableCell className="tnum text-right font-medium">{quantity(line.remaining_quantity)}</TableCell>
                      <TableCell className="hidden md:table-cell">
                        <Meter value={used} max={total} tone={used >= total ? "warning" : "blue"} />
                      </TableCell>
                      <TableCell className="tnum text-right">{money(line.line_total, po.currency)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        </Card>

        <Card>
          <CardHeader title="Invoices against this PO" />
          {po.invoices.length === 0 ? (
            <EmptyState title="No invoices yet" className="py-6" />
          ) : (
            <div className="border-t">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <TableHead>Invoice</TableHead>
                    <TableHead className="hidden md:table-cell">Date</TableHead>
                    <TableHead className="text-right">Total</TableHead>
                    <TableHead className="hidden text-right md:table-cell">Consumed from PO</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {po.invoices.map((invoice) => (
                    <TableRow key={invoice.id} className="cursor-pointer" onClick={() => navigate(`/invoices/${invoice.id}`)}>
                      <TableCell className="font-medium">{invoice.invoice_number ?? "Not readable"}</TableCell>
                      <TableCell className="tnum hidden text-ink-2 md:table-cell">{dateShort(invoice.invoice_date)}</TableCell>
                      <TableCell className="tnum text-right">{money(invoice.total_amount, invoice.currency)}</TableCell>
                      <TableCell className="tnum hidden text-right text-ink-2 md:table-cell">
                        {invoice.allocated_amount ? money(invoice.allocated_amount, po.currency) : "—"}
                      </TableCell>
                      <TableCell>
                        <StatusBadge status={invoice.status} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </Card>
      </div>
    </>
  )
}
