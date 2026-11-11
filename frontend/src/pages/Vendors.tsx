import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { Building2, Search } from "lucide-react"
import { useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { Card, EmptyState, ErrorState, KeyValue, PageHeader, SegmentedControl, Skeleton, TableSkeleton } from "@/components/shared/primitives"
import { PoStatus, StatusBadge, VendorStatus } from "@/components/shared/status"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { money } from "@/lib/format"
import { cn } from "@/lib/utils"

function VendorDrawer({ vendorId, onClose }: { vendorId: string | null; onClose: () => void }) {
  const { data, isLoading } = useQuery({
    queryKey: ["vendor", vendorId],
    queryFn: () => api.vendor(vendorId!),
    enabled: vendorId !== null,
  })
  return (
    <Sheet open={vendorId !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-[480px]">
        <SheetHeader className="border-b">
          <SheetTitle>{data?.name ?? "Vendor"}</SheetTitle>
          <SheetDescription>{data?.code}</SheetDescription>
        </SheetHeader>
        <div className="scroll-thin flex-1 space-y-5 overflow-y-auto p-4">
          {isLoading && <Skeleton className="h-40" />}
          {data && (
            <>
              <dl className="divide-y divide-line">
                <KeyValue label="Status" value={<VendorStatus status={data.status} />} />
                <KeyValue label="Tax ID" value={data.tax_id ?? "—"} mono />
                <KeyValue label="Country" value={data.country} />
                <KeyValue label="Permitted currencies" value={data.allowed_currencies.join(", ")} />
                <KeyValue label="Payment terms" value={`${data.payment_terms_days} days`} />
                <KeyValue label="Contact" value={data.contact_email ?? "—"} />
              </dl>
              <p className="text-sm text-ink-2">{data.address}</p>
              {data.status_reason && (
                <p className="rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-sm text-warning-ink">
                  {data.status_reason}
                </p>
              )}
              <section>
                <h3 className="mb-1.5 text-sm font-semibold">Purchase orders</h3>
                <ul className="divide-y divide-line rounded-md border">
                  {data.purchase_orders.map((po) => (
                    <li key={po.id}>
                      <Link
                        to={`/purchase-orders/${po.id}`}
                        className="flex items-center justify-between gap-3 px-3 py-2 text-sm transition-colors hover:bg-surface-muted"
                      >
                        <span className="font-medium text-ink">{po.po_number}</span>
                        <span className="tnum ml-auto text-xs text-ink-3">{money(po.approved_amount, po.currency)}</span>
                        <PoStatus status={po.status} />
                      </Link>
                    </li>
                  ))}
                  {data.purchase_orders.length === 0 && <li className="px-3 py-2 text-sm text-ink-3">None yet.</li>}
                </ul>
              </section>
              <section>
                <h3 className="mb-1.5 text-sm font-semibold">Recent invoices</h3>
                <ul className="divide-y divide-line rounded-md border">
                  {data.invoices.map((invoice) => (
                    <li key={invoice.id}>
                      <Link
                        to={`/invoices/${invoice.id}`}
                        className="flex items-center justify-between gap-3 px-3 py-2 text-sm transition-colors hover:bg-surface-muted"
                      >
                        <span className="min-w-0 truncate text-ink">{invoice.invoice_number ?? "Not readable"}</span>
                        <span className="tnum ml-auto shrink-0 text-xs text-ink-3">{money(invoice.total_amount, invoice.currency)}</span>
                        <StatusBadge status={invoice.status} />
                      </Link>
                    </li>
                  ))}
                  {data.invoices.length === 0 && <li className="px-3 py-2 text-sm text-ink-3">None yet.</li>}
                </ul>
              </section>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}

export default function VendorsPage() {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState("")
  const status = params.get("status") ?? "all"
  const selected = params.get("vendor")

  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["vendors", q, status],
    queryFn: () => api.vendors({ q, status: status === "all" ? undefined : status }),
    placeholderData: keepPreviousData,
  })

  const update = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) next.delete(key)
      else next.set(key, value)
    }
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader title="Vendors" description="The approved vendor master that every invoice is verified against." />
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2.5">
          <div className="relative min-w-[200px] flex-1 sm:max-w-[280px]">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-4" aria-hidden />
            <Input
              value={q}
              onChange={(event) => setQ(event.target.value)}
              placeholder="Name, ID or tax ID"
              aria-label="Search vendors"
              className="h-8 pl-8 shadow-none"
            />
          </div>
          <SegmentedControl
            label="Vendor status"
            value={status}
            onChange={(value) => update({ status: value === "all" ? null : value })}
            options={[
              { value: "all", label: "All" },
              { value: "approved", label: "Approved" },
              { value: "pending", label: "Pending" },
              { value: "blocked", label: "Blocked" },
            ]}
          />
        </div>
        {isLoading && <TableSkeleton rows={10} columns={6} />}
        {isError && <ErrorState message={error.message} onRetry={() => refetch()} />}
        {data && data.items.length === 0 && <EmptyState icon={Building2} title="No vendors match" />}
        {data && data.items.length > 0 && (
          <div className={cn("transition-opacity duration-150", isPlaceholderData && "opacity-60")}>
            <Table>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead>Vendor</TableHead>
                  <TableHead className="hidden md:table-cell">Tax ID</TableHead>
                  <TableHead className="hidden lg:table-cell">Country</TableHead>
                  <TableHead className="hidden lg:table-cell">Currencies</TableHead>
                  <TableHead className="text-right">POs</TableHead>
                  <TableHead className="text-right">Invoices</TableHead>
                  <TableHead>Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((vendor) => (
                  <TableRow key={vendor.id} className="cursor-pointer" onClick={() => update({ vendor: vendor.id })}>
                    <TableCell className="max-w-[300px]">
                      <button type="button" className="block max-w-full truncate rounded-sm text-left font-medium text-ink hover:text-blue">
                        {vendor.name}
                      </button>
                      <span className="text-xs text-ink-3">{vendor.code}</span>
                    </TableCell>
                    <TableCell className="hidden font-mono text-xs text-ink-2 md:table-cell">{vendor.tax_id ?? "—"}</TableCell>
                    <TableCell className="hidden text-ink-2 lg:table-cell">{vendor.country}</TableCell>
                    <TableCell className="hidden text-ink-2 lg:table-cell">{vendor.allowed_currencies.join(", ")}</TableCell>
                    <TableCell className="tnum text-right text-ink-2">{vendor.po_count}</TableCell>
                    <TableCell className="tnum text-right text-ink-2">{vendor.invoice_count}</TableCell>
                    <TableCell>
                      <VendorStatus status={vendor.status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </Card>
      <VendorDrawer vendorId={selected} onClose={() => update({ vendor: null })} />
    </>
  )
}
