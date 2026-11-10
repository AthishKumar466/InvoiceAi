import { motion, useReducedMotion } from "motion/react"
import { useState } from "react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as ChartTooltip,
  XAxis,
  YAxis,
} from "recharts"
import { Card, CardHeader, SegmentedControl } from "@/components/shared/primitives"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { duration, monthLabel, monthYear } from "@/lib/format"
import type { MonthlyRow } from "@/lib/types"
import { cn } from "@/lib/utils"

// Chart marks follow one spec: bars at most 24px with 4px rounded ends, 2px gaps between
// touching fills, hairline solid grid, and a table view beside every chart. Status colours
// are used only where the colour means status. Text never wears the data colour.
export const STATUS_SERIES = [
  { key: "approved", label: "Approved", color: "var(--success)" },
  { key: "needs_review", label: "Needs review", color: "var(--warning)" },
  { key: "rejected", label: "Rejected", color: "var(--danger)" },
] as const

const AXIS = { fill: "var(--ink-3)", fontSize: 12 }

export function ChartCard({
  title,
  subtitle,
  chart,
  table,
  className,
}: {
  title: string
  subtitle?: string
  chart: React.ReactNode
  table: React.ReactNode
  className?: string
}) {
  const [view, setView] = useState<"chart" | "table">("chart")
  return (
    <Card className={cn("flex flex-col", className)}>
      <CardHeader
        title={title}
        subtitle={subtitle}
        actions={
          <SegmentedControl
            size="sm"
            label={`${title} view`}
            value={view}
            onChange={setView}
            options={[
              { value: "chart", label: "Chart" },
              { value: "table", label: "Table" },
            ]}
          />
        }
      />
      <div className="flex-1 px-4 pb-4">{view === "chart" ? chart : table}</div>
    </Card>
  )
}

export function Legend({ items }: { items: { label: string; color: string; value?: React.ReactNode }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          <span className="size-2 rounded-[2px]" style={{ background: item.color }} aria-hidden />
          {item.label}
          {item.value !== undefined && <span className="tnum font-medium text-ink">{item.value}</span>}
        </li>
      ))}
    </ul>
  )
}

interface BarShapeProps {
  x?: number
  y?: number
  width?: number
  height?: number
  fill?: string
  dataKey?: string
  payload?: MonthlyRow
}

/** One stacked segment: rounded only at the top of the stack, with a surface gap. */
function StackSegment({ x = 0, y = 0, width = 0, height = 0, fill, dataKey, payload }: BarShapeProps) {
  if (height <= 0 || !payload) return null
  const present = STATUS_SERIES.filter((series) => (payload[series.key] ?? 0) > 0).map((series) => series.key)
  const isTop = present[present.length - 1] === dataKey
  const isBottom = present[0] === dataKey
  const top = y + (isTop ? 0 : 1)
  const bottom = y + height - (isBottom ? 0 : 1)
  const h = Math.max(bottom - top, 1)
  if (!isTop) return <rect x={x} y={top} width={width} height={h} fill={fill} />
  const r = Math.min(4, h, width / 2)
  return (
    <path
      d={`M${x},${top + h} V${top + r} Q${x},${top} ${x + r},${top} H${x + width - r} Q${x + width},${top} ${x + width},${top + r} V${top + h} Z`}
      fill={fill}
    />
  )
}

interface TooltipPayload {
  payload?: MonthlyRow
}

function StatusTooltip({ active, payload }: { active?: boolean; payload?: TooltipPayload[] }) {
  const row = payload?.[0]?.payload
  if (!active || !row) return null
  return (
    <div className="rounded-md border bg-surface px-2.5 py-2 shadow-md">
      <p className="mb-1 text-xs text-ink-3">{monthYear(row.month)}</p>
      <ul className="space-y-0.5">
        {STATUS_SERIES.map((series) => (
          <li key={series.key} className="flex items-center gap-2 text-xs">
            <span className="h-0.5 w-3 rounded-full" style={{ background: series.color }} aria-hidden />
            <span className="tnum w-4 font-semibold text-ink">{row[series.key]}</span>
            <span className="text-ink-3">{series.label}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function MonthlyStatusChart({ rows, height = 220 }: { rows: MonthlyRow[]; height?: number }) {
  const reduced = useReducedMotion()
  return (
    <div>
      <div className="mb-2">
        <Legend items={STATUS_SERIES.map(({ label, color }) => ({ label, color }))} />
      </div>
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 6, right: 4, bottom: 0, left: -24 }}>
            <CartesianGrid vertical={false} stroke="var(--line)" />
            <XAxis
              dataKey="month"
              tickFormatter={monthLabel}
              tickLine={false}
              axisLine={{ stroke: "var(--line-strong)" }}
              tick={AXIS}
              tickMargin={6}
            />
            <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS} width={48} />
            <ChartTooltip cursor={{ fill: "var(--sunken)", opacity: 0.7 }} content={<StatusTooltip />} />
            {STATUS_SERIES.map((series) => (
              <Bar
                key={series.key}
                dataKey={series.key}
                stackId="status"
                fill={series.color}
                maxBarSize={24}
                shape={<StackSegment />}
                isAnimationActive={!reduced}
                animationDuration={500}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export function MonthlyTable({ rows }: { rows: MonthlyRow[] }) {
  return (
    <table className="tnum w-full text-sm">
      <thead>
        <tr className="border-b text-left text-xs text-ink-3">
          <th className="py-1.5 font-medium">Month</th>
          <th className="py-1.5 text-right font-medium">Approved</th>
          <th className="py-1.5 text-right font-medium">Needs review</th>
          <th className="py-1.5 text-right font-medium">Rejected</th>
          <th className="py-1.5 text-right font-medium">Total</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.month} className="border-b border-line last:border-0">
            <td className="py-1.5">{monthYear(row.month)}</td>
            <td className="py-1.5 text-right">{row.approved}</td>
            <td className="py-1.5 text-right">{row.needs_review}</td>
            <td className="py-1.5 text-right">{row.rejected}</td>
            <td className="py-1.5 text-right font-medium">{row.total}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** One whole split into parts. A tall segmented bar, used instead of a donut. */
export function SegmentedBar({ parts }: { parts: { label: string; value: number; color: string; dark?: boolean }[] }) {
  const total = parts.reduce((sum, part) => sum + part.value, 0)
  const reduced = useReducedMotion()
  return (
    <div>
      <div
        className="flex h-7 gap-0.5"
        role="img"
        aria-label={parts.map((part) => `${part.label}: ${part.value}`).join(", ")}
      >
        {parts
          .filter((part) => part.value > 0)
          .map((part, index) => {
            const share = total ? (part.value / total) * 100 : 0
            return (
              <Tooltip key={part.label}>
                <TooltipTrigger asChild>
                  <motion.div
                    tabIndex={0}
                    initial={reduced ? false : { opacity: 0, scaleX: 0.6 }}
                    animate={{ opacity: 1, scaleX: 1 }}
                    transition={{ duration: 0.4, delay: index * 0.06, ease: [0.22, 1, 0.36, 1] }}
                    style={{ width: `${share}%`, background: part.color, transformOrigin: "left" }}
                    className="flex min-w-1 items-center overflow-hidden rounded-[4px] px-2 outline-offset-2"
                  >
                    {share >= 14 && (
                      <span className={cn("tnum text-xs font-semibold", part.dark ? "text-ink" : "text-white")}>
                        {Math.round(share)}%
                      </span>
                    )}
                  </motion.div>
                </TooltipTrigger>
                <TooltipContent>
                  {part.label}: {part.value} of {total} ({Math.round(share)}%)
                </TooltipContent>
              </Tooltip>
            )
          })}
      </div>
      <div className="mt-2.5">
        <Legend items={parts.map((part) => ({ label: part.label, color: part.color, value: part.value }))} />
      </div>
    </div>
  )
}

/** Ranked horizontal bars for nominal categories: one series, so one colour. */
export function RankedBars({
  rows,
  formatValue,
}: {
  rows: { label: string; value: number; note?: string }[]
  formatValue?: (value: number) => string
}) {
  const max = Math.max(1, ...rows.map((row) => row.value))
  const reduced = useReducedMotion()
  return (
    <ul className="space-y-2">
      {rows.map((row, index) => (
        <li key={row.label}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-xs">
            <span className="min-w-0 truncate text-ink-2" title={row.label}>
              {row.label}
            </span>
            <span className="tnum shrink-0 font-medium text-ink">
              {formatValue ? formatValue(row.value) : row.value}
              {row.note && <span className="ml-1 font-normal text-ink-3">{row.note}</span>}
            </span>
          </div>
          <div className="h-2 rounded-full bg-sunken">
            <motion.div
              className="h-full rounded-full bg-blue"
              initial={reduced ? false : { width: 0 }}
              animate={{ width: `${(row.value / max) * 100}%` }}
              transition={{ duration: 0.5, delay: index * 0.03, ease: [0.22, 1, 0.36, 1] }}
            />
          </div>
        </li>
      ))}
    </ul>
  )
}

function TimeTooltip({
  active,
  payload,
}: {
  active?: boolean
  payload?: { payload?: { month: string; avg_ms: number; invoices: number } }[]
}) {
  const row = payload?.[0]?.payload
  if (!active || !row) return null
  return (
    <div className="rounded-md border bg-surface px-2.5 py-2 shadow-md">
      <p className="text-xs text-ink-3">{monthYear(row.month)}</p>
      <p className="tnum text-xs font-semibold text-ink">{duration(row.avg_ms)}</p>
      <p className="text-xs text-ink-3">
        {row.invoices} invoice{row.invoices === 1 ? "" : "s"}
      </p>
    </div>
  )
}

export function ProcessingTimeChart({
  rows,
  height = 200,
}: {
  rows: { month: string; avg_ms: number; invoices: number }[]
  height?: number
}) {
  const reduced = useReducedMotion()
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis
            dataKey="month"
            tickFormatter={monthLabel}
            tickLine={false}
            axisLine={{ stroke: "var(--line-strong)" }}
            tick={AXIS}
            tickMargin={6}
          />
          <YAxis
            tickLine={false}
            axisLine={false}
            tick={AXIS}
            width={52}
            tickFormatter={(value: number) => (value === 0 ? "0" : duration(value))}
          />
          <ChartTooltip cursor={{ stroke: "var(--line-strong)" }} content={<TimeTooltip />} />
          <Line
            type="linear"
            dataKey="avg_ms"
            stroke="var(--accent-blue)"
            strokeWidth={2}
            dot={{ r: 4, fill: "var(--accent-blue)", stroke: "var(--surface)", strokeWidth: 2 }}
            activeDot={{ r: 5, stroke: "var(--surface)", strokeWidth: 2 }}
            isAnimationActive={!reduced}
            animationDuration={500}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
