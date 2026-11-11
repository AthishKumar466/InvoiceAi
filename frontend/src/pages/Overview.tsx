import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { ArrowUpRight, FileStack, ShieldCheck, Upload } from "lucide-react"
import { Link, useSearchParams } from "react-router-dom"
import {
  ChartCard,
  MonthlyStatusChart,
  MonthlyTable,
  SegmentedBar,
} from "@/components/charts/charts"
import { FooterNote } from "@/components/layout/AppShell"
import { Card, CardHeader, EmptyState, ErrorState, Meter, PageHeader, SegmentedControl, Skeleton } from "@/components/shared/primitives"
import { CountUp, KpiCard } from "@/components/shared/KpiCard"
import { StartHere } from "@/components/shared/StartHere"
import { Pill, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"
import { duration, money, moneyCompact, relative } from "@/lib/format"
import type { Overview, Scope } from "@/lib/types"
import { cn } from "@/lib/utils"

const SCOPES: { value: Scope; label: string }[] = [
  { value: "all", label: "All data" },
  { value: "seed", label: "Demo seed" },
  { value: "live", label: "Live uploads" },
]

function ValueKpi({ data, index }: { data: Overview; index: number }) {
  const [primary, ...others] = data.value_by_currency
  return (
    <KpiCard
      index={index}
      label="Total invoice value"
      value={
        primary ? (
          <CountUp value={Number(primary.amount)} format={(value) => moneyCompact(value, primary.currency)} />
        ) : (
          "—"
        )
      }
      detail={
        others.length
          ? `plus ${others.map((row) => moneyCompact(row.amount, row.currency)).join(", ")}`
          : "One currency, no conversion applied"
      }
    />
  )
}

function Kpis({ data }: { data: Overview }) {
  const { totals } = data
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      <KpiCard
        index={0}
        label="Total invoices"
        value={<CountUp value={totals.invoices} />}
        detail={`${data.counts.seed} seeded, ${data.counts.live} live`}
      />
      <ValueKpi data={data} index={1} />
      <Link to="/inbox?status=APPROVED" className="min-w-0 transition-opacity hover:opacity-80">
        <KpiCard
          index={2}
          tone="success"
          label="Approved"
          value={<CountUp value={totals.approved} />}
          detail={`${data.approval_rate}% of decided`}
        />
      </Link>
      <Link to="/inbox?status=NEEDS_REVIEW" className="min-w-0 transition-opacity hover:opacity-80">
        <KpiCard
          index={3}
          tone="warning"
          label="Pending review"
          value={<CountUp value={totals.needs_review} />}
          detail="Awaiting a person"
        />
      </Link>
      <Link to="/inbox?status=REJECTED" className="min-w-0 transition-opacity hover:opacity-80">
        <KpiCard
          index={4}
          tone="danger"
          label="Rejected"
          value={<CountUp value={totals.rejected} />}
          detail="Confirmed violations"
        />
      </Link>
      <KpiCard
        index={5}
        label="Average processing"
        value={data.avg_processing_ms === null ? "—" : <CountUp value={data.avg_processing_ms} format={(v) => duration(v)} />}
        detail="Measured on the server"
      />
    </div>
  )
}

function StatusShare({ data }: { data: Overview }) {
  const { totals } = data
  return (
    <Card>
      <CardHeader title="Status distribution" subtitle={`Across ${totals.invoices} invoices`} />
      <div className="px-4 pb-4">
        <SegmentedBar
          parts={[
            { label: "Approved", value: totals.approved, color: "var(--success)" },
            { label: "Needs review", value: totals.needs_review, color: "var(--warning)", dark: true },
            { label: "Rejected", value: totals.rejected, color: "var(--danger)" },
          ]}
        />
      </div>
    </Card>
  )
}

function ExceptionAlerts({ data }: { data: Overview }) {
  const total = data.exceptions.reduce((sum, row) => sum + row.count, 0)
  return (
    <Card className="flex-1">
      <CardHeader
        title="Exception alerts"
        subtitle={total ? `${total} open` : undefined}
        actions={
          <Link to="/exceptions" className="text-xs font-medium text-blue hover:text-blue-hover">
            View all
          </Link>
        }
      />
      {data.exceptions.length ? (
        <ul className="px-1.5 pb-2">
          {data.exceptions.slice(0, 5).map((row) => (
            <li key={row.type}>
              <Link
                to={`/exceptions?type=${row.type}`}
                className="flex items-center justify-between rounded-md px-2.5 py-1.5 text-sm transition-colors hover:bg-surface-muted"
              >
                <span className="truncate text-ink-2">{row.label}</span>
                <span className="tnum ml-3 font-medium text-ink">{row.count}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState icon={ShieldCheck} title="No open exceptions" className="py-6" />
      )}
    </Card>
  )
}

function RecentActivity({ data }: { data: Overview }) {
  return (
    <Card className="lg:col-span-3">
      <CardHeader
        title="Recent activity"
        actions={
          <Link to="/inbox" className="text-xs font-medium text-blue hover:text-blue-hover">
            Open inbox
          </Link>
        }
      />
      <ul className="divide-y divide-line border-t">
        {data.recent.map((invoice) => (
          <li key={invoice.id}>
            <Link
              to={`/invoices/${invoice.id}`}
              className="group flex items-center gap-3 px-4 py-2 transition-colors hover:bg-surface-muted"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-ink">
                  {invoice.vendor_name ?? "Unidentified vendor"}
                </p>
                <p className="truncate text-xs text-ink-3">
                  {invoice.invoice_number ?? "Number not readable"} · {relative(invoice.submitted_at)}
                </p>
              </div>
              <span className="tnum hidden text-sm text-ink sm:block">{money(invoice.total_amount, invoice.currency)}</span>
              <StatusBadge status={invoice.status} />
              <ArrowUpRight className="size-3.5 text-ink-4 opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function VendorInsights({ data }: { data: Overview }) {
  return (
    <Card className="lg:col-span-2">
      <CardHeader title="Vendor insights" subtitle="Share of each vendor's invoices that were flagged" />
      <ul className="divide-y divide-line border-t">
        {data.vendors.map((vendor) => (
          <li key={vendor.vendor} className="px-4 py-2">
            <div className="flex items-baseline justify-between gap-3">
              <p className="min-w-0 truncate text-sm text-ink" title={vendor.vendor}>
                {vendor.vendor}
              </p>
              <p className="tnum shrink-0 text-xs text-ink-3">
                {vendor.flagged} of {vendor.invoices}
              </p>
            </div>
            <Meter
              value={vendor.flagged}
              max={vendor.invoices}
              tone={vendor.flagged_rate >= 50 ? "warning" : "blue"}
              className="mt-1.5"
            />
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Loading() {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading dashboard">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {Array.from({ length: 6 }, (_, index) => (
          <Skeleton key={index} className="h-[92px] rounded-lg" />
        ))}
      </div>
      <Skeleton className="h-80 rounded-lg" />
    </div>
  )
}

export default function OverviewPage() {
  const [params, setParams] = useSearchParams()
  const scope = (params.get("scope") as Scope) || "all"
  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["overview", scope],
    queryFn: () => api.overview(scope),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.seeding ? 2000 : false),
  })

  return (
    <>
      <PageHeader
        title="Overview"
        description="Every figure is calculated from invoices in the database."
        actions={
          <>
            {data?.seeding && <Pill tone="info">Preparing demo data</Pill>}
            <SegmentedControl
              label="Data shown"
              options={SCOPES}
              value={scope}
              onChange={(value) => setParams(value === "all" ? {} : { scope: value })}
            />
          </>
        }
      />
      <StartHere />
      {isLoading && <Loading />}
      {isError && (
        <Card>
          <ErrorState message={error.message} onRetry={() => refetch()} />
        </Card>
      )}
      {data && data.totals.invoices === 0 && (
        <Card>
          <EmptyState
            icon={FileStack}
            title={scope === "live" ? "No live uploads yet" : "No invoices yet"}
            description="Upload an invoice to see it processed here."
            action={
              <Button size="sm" asChild>
                <Link to="/upload">
                  <Upload />
                  Upload invoice
                </Link>
              </Button>
            }
          />
        </Card>
      )}
      {data && data.totals.invoices > 0 && (
        <div className={cn("space-y-3 transition-opacity duration-200", isPlaceholderData && "opacity-60")}>
          <Kpis data={data} />
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
            <ChartCard
              className="lg:col-span-2"
              title="Processing trend"
              subtitle="Invoices by month of submission and current status"
              chart={<MonthlyStatusChart rows={data.monthly} height={252} />}
              table={<MonthlyTable rows={data.monthly} />}
            />
            <div className="flex flex-col gap-3">
              <StatusShare data={data} />
              <ExceptionAlerts data={data} />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-5">
            <RecentActivity data={data} />
            <VendorInsights data={data} />
          </div>
        </div>
      )}
      <FooterNote />
    </>
  )
}
