import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { BarChart3 } from "lucide-react"
import { useSearchParams } from "react-router-dom"
import {
  ChartCard,
  MonthlyStatusChart,
  MonthlyTable,
  ProcessingTimeChart,
  RankedBars,
} from "@/components/charts/charts"
import { CountUp, KpiCard } from "@/components/shared/KpiCard"
import { Card, EmptyState, ErrorState, PageHeader, SegmentedControl, Skeleton } from "@/components/shared/primitives"
import { api } from "@/lib/api"
import { duration, money, monthYear } from "@/lib/format"
import type { Scope } from "@/lib/types"
import { cn } from "@/lib/utils"

const SOURCE_LABELS: Record<string, string> = {
  gemini: "Gemini",
  cache: "Cached Gemini result",
  local: "Local parser",
  fixture: "Test fixture",
}
const METHOD_LABELS: Record<string, string> = { text: "Text layer", ocr: "OCR" }

function SimpleTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <table className="tnum w-full text-sm">
      <thead>
        <tr className="border-b text-xs text-ink-3">
          {head.map((label, index) => (
            <th key={label} className={cn("py-1.5 font-medium", index === 0 ? "text-left" : "text-right")}>
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => (
          <tr key={index} className="border-b border-line last:border-0">
            {row.map((cell, column) => (
              <td key={column} className={cn("py-1.5", column === 0 ? "max-w-[240px] truncate text-left" : "text-right")}>
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function AnalyticsPage() {
  const [params, setParams] = useSearchParams()
  const scope = (params.get("scope") as Scope) || "all"
  const { data, isLoading, isError, error, refetch, isPlaceholderData } = useQuery({
    queryKey: ["analytics", scope],
    queryFn: () => api.analytics(scope),
    placeholderData: keepPreviousData,
  })

  return (
    <>
      <PageHeader
        title="Analytics"
        description="Calculated from stored records each time this page loads."
        actions={
          <SegmentedControl
            label="Data shown"
            value={scope}
            onChange={(value) => setParams(value === "all" ? {} : { scope: value })}
            options={[
              { value: "all", label: "All data" },
              { value: "seed", label: "Demo seed" },
              { value: "live", label: "Live uploads" },
            ]}
          />
        }
      />
      {isLoading && (
        <div className="space-y-3" aria-busy="true" aria-label="Loading analytics">
          <Skeleton className="h-24 rounded-lg" />
          <Skeleton className="h-72 rounded-lg" />
        </div>
      )}
      {isError && (
        <Card>
          <ErrorState message={error.message} onRetry={() => refetch()} />
        </Card>
      )}
      {data && data.rates.decided === 0 && (
        <Card>
          <EmptyState icon={BarChart3} title="No decided invoices in this view" description="Process an invoice to see figures here." />
        </Card>
      )}
      {data && data.rates.decided > 0 && (
        <div className={cn("space-y-3 transition-opacity duration-200", isPlaceholderData && "opacity-60")}>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <KpiCard index={0} label="Invoices decided" value={<CountUp value={data.rates.decided} />} detail="Approved, review or rejected" />
            <KpiCard
              index={1}
              tone="success"
              label="Approval rate"
              value={<CountUp value={data.rates.approval} format={(value) => `${value.toFixed(1)}%`} />}
              detail="Of all decided invoices"
            />
            <KpiCard
              index={2}
              tone="warning"
              label="Review rate"
              value={<CountUp value={data.rates.review} format={(value) => `${value.toFixed(1)}%`} />}
              detail="Still waiting for a person"
            />
            <KpiCard
              index={3}
              tone="danger"
              label="Rejection rate"
              value={<CountUp value={data.rates.rejection} format={(value) => `${value.toFixed(1)}%`} />}
              detail="Confirmed policy violations"
            />
          </div>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <ChartCard
              title="Monthly volume and outcomes"
              subtitle="By month of submission"
              chart={<MonthlyStatusChart rows={data.monthly} height={230} />}
              table={<MonthlyTable rows={data.monthly} />}
            />
            <ChartCard
              title="Average processing time"
              subtitle="Server-measured time per invoice, by month"
              chart={<ProcessingTimeChart rows={data.processing_by_month} height={254} />}
              table={
                <SimpleTable
                  head={["Month", "Invoices", "Average"]}
                  rows={data.processing_by_month.map((row) => [monthYear(row.month), row.invoices, duration(row.avg_ms)])}
                />
              }
            />
          </div>

          <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
            <ChartCard
              title="Vendor volume"
              subtitle="Invoices received per vendor"
              chart={
                <RankedBars
                  rows={data.vendors.slice(0, 8).map((vendor) => ({
                    label: vendor.vendor,
                    value: vendor.invoices,
                    note: vendor.flagged ? `${vendor.flagged} flagged` : undefined,
                  }))}
                />
              }
              table={
                <SimpleTable
                  head={["Vendor", "Invoices", "Flagged", "Value"]}
                  rows={data.vendors.map((vendor) => [
                    vendor.vendor,
                    vendor.invoices,
                    vendor.flagged,
                    vendor.value_by_currency.map((item) => money(item.amount, item.currency)).join(", "),
                  ])}
                />
              }
            />
            <ChartCard
              title="Open exceptions by type"
              subtitle="What most often needs a person"
              chart={
                data.exceptions.length ? (
                  <RankedBars rows={data.exceptions.map((row) => ({ label: row.label, value: row.count }))} />
                ) : (
                  <EmptyState title="No open exceptions" className="py-8" />
                )
              }
              table={<SimpleTable head={["Type", "Open"]} rows={data.exceptions.map((row) => [row.label, row.count])} />}
            />
            <ChartCard
              title="How documents were read"
              subtitle="Processing time depends on the route taken"
              chart={
                <dl className="divide-y divide-line text-sm">
                  {data.extraction_sources.map((row) => (
                    <div key={row.source} className="flex justify-between py-1.5">
                      <dt className="text-ink-3">Read by {SOURCE_LABELS[row.source] ?? row.source}</dt>
                      <dd className="tnum font-medium text-ink">
                        {row.count} invoice{row.count === 1 ? "" : "s"}
                      </dd>
                    </div>
                  ))}
                  {data.processing_by_method.map((row) => (
                    <div key={row.method} className="flex justify-between py-1.5">
                      <dt className="text-ink-3">
                        {METHOD_LABELS[row.method] ?? row.method} ({row.invoices})
                      </dt>
                      <dd className="tnum font-medium text-ink">{duration(row.avg_ms)} average</dd>
                    </div>
                  ))}
                </dl>
              }
              table={
                <SimpleTable
                  head={["Route", "Invoices", "Average", "Slowest"]}
                  rows={data.processing_by_method.map((row) => [
                    METHOD_LABELS[row.method] ?? row.method,
                    row.invoices,
                    duration(row.avg_ms),
                    duration(row.max_ms),
                  ])}
                />
              }
            />
          </div>
        </div>
      )}
    </>
  )
}
