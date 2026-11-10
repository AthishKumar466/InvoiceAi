import { ArrowUpRight, CircleSlash } from "lucide-react"
import { Link } from "react-router-dom"
import { Card, CardHeader, EmptyState, Meter } from "@/components/shared/primitives"
import { Pill } from "@/components/shared/status"
import { dateShort, money, quantity } from "@/lib/format"
import type { ComparisonLine, InvoiceDetail } from "@/lib/types"
import { cn } from "@/lib/utils"

function MatchPill({ line }: { line: ComparisonLine }) {
  if (line.match_status === "matched") return <Pill tone="success">Matched</Pill>
  if (line.match_status === "weak") return <Pill tone="warning">Unclear {line.match_score}%</Pill>
  return <Pill tone="danger">Not on PO</Pill>
}

function PriceCell({ line, currency }: { line: ComparisonLine; currency: string }) {
  const expected = line.po_line?.unit_price
  const variance = line.price_variance_pct === null ? null : Number(line.price_variance_pct)
  if (expected === undefined) return <span className="text-ink-4">—</span>
  return (
    <div className="text-right">
      <p className={cn("tnum", line.price_over_tolerance && "font-semibold text-danger-ink")}>
        {money(line.net_unit_price ?? line.unit_price, currency)}
      </p>
      <p className="tnum text-xs text-ink-3">PO {money(expected, currency)}</p>
      {variance !== null && variance !== 0 && (
        <p className={cn("tnum text-xs font-medium", line.price_over_tolerance ? "text-danger-ink" : "text-warning-ink")}>
          {variance > 0 ? "+" : ""}
          {variance}%
        </p>
      )}
    </div>
  )
}

function QuantityCell({ line }: { line: ComparisonLine }) {
  const po = line.po_line
  if (!po) return <span className="tnum">{quantity(line.quantity)}</span>
  return (
    <div className="text-right">
      <p className="tnum">{quantity(line.quantity)}</p>
      <p className="tnum text-xs text-ink-3">of {quantity(po.quantity)} ordered</p>
    </div>
  )
}

export function PoComparisonPanel({ invoice }: { invoice: InvoiceDetail }) {
  const comparison = invoice.po_comparison
  if (!comparison) {
    return (
      <Card>
        <EmptyState
          icon={CircleSlash}
          title="No purchase order identified"
          description="The invoice could not be linked to a PO. Correcting the PO reference will compare it."
        />
      </Card>
    )
  }
  const { po, lines, unbilled_po_lines: unbilled } = comparison
  const currency = po.currency
  const consumed = Number(po.consumed_amount)
  const approved = Number(po.approved_amount)
  return (
    <div className="space-y-3">
      <Card>
        <CardHeader
          title={
            <Link to={`/purchase-orders/${po.id}`} className="inline-flex items-center gap-1 hover:text-blue">
              {po.po_number}
              <ArrowUpRight className="size-3.5" aria-hidden />
            </Link>
          }
          subtitle={po.description ?? po.vendor_name}
          actions={<Pill tone="neutral">Tolerance {po.tolerance_pct}%</Pill>}
        />
        <div className="px-4 pb-3.5">
          <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
              <p className="text-xs text-ink-3">Approved value</p>
              <p className="tnum font-medium">{money(po.approved_amount, currency)}</p>
            </div>
            <div>
              <p className="text-xs text-ink-3">Consumed</p>
              <p className="tnum font-medium">{money(po.consumed_amount, currency)}</p>
            </div>
            <div>
              <p className="text-xs text-ink-3">Remaining</p>
              <p className="tnum font-medium">{money(po.remaining_amount, currency)}</p>
            </div>
            <div>
              <p className="text-xs text-ink-3">Valid until</p>
              <p className="tnum font-medium">{dateShort(po.valid_until)}</p>
            </div>
          </div>
          <Meter value={consumed} max={approved} className="mt-3" tone={consumed >= approved ? "warning" : "blue"} />
        </div>
      </Card>

      <Card>
        <CardHeader title="Line comparison" subtitle="Invoice lines beside what the PO allows. Prices are compared before tax." />
        <div className="scroll-thin overflow-x-auto border-t">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-xs text-ink-3">
              <tr className="border-b text-left">
                <th className="py-2 pr-2 pl-4 font-medium">Invoice line</th>
                <th className="px-2 py-2 text-right font-medium">Quantity</th>
                <th className="px-2 py-2 text-right font-medium">Unit price</th>
                <th className="px-2 py-2 text-right font-medium">Amount</th>
                <th className="py-2 pr-4 pl-2 font-medium">Result</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line) => (
                <tr
                  key={line.line_no}
                  className={cn(
                    "border-b border-line align-top last:border-0",
                    line.match_status === "unmatched" && "bg-danger-soft/40",
                    line.price_over_tolerance && "bg-danger-soft/40",
                  )}
                >
                  <td className="max-w-[260px] min-w-[170px] py-2 pr-2 pl-4">
                    <p className="truncate text-ink" title={line.description ?? undefined}>
                      {line.description ?? "—"}
                    </p>
                    <p className="truncate text-xs text-ink-3">
                      {line.po_line ? `PO line ${line.po_line.line_no}: ${line.po_line.description}` : "No matching PO line"}
                    </p>
                  </td>
                  <td className="px-2 py-2 text-right whitespace-nowrap">
                    <QuantityCell line={line} />
                  </td>
                  <td className="px-2 py-2 whitespace-nowrap">
                    <PriceCell line={line} currency={currency} />
                  </td>
                  <td className="tnum px-2 py-2 text-right font-medium whitespace-nowrap">
                    {money(line.line_total, invoice.currency)}
                  </td>
                  <td className="py-2 pr-4 pl-2 whitespace-nowrap">
                    <MatchPill line={line} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {unbilled.length > 0 && (
        <Card>
          <CardHeader title="PO lines not on this invoice" subtitle="Normal when a PO is billed in parts" />
          <ul className="divide-y divide-line border-t">
            {unbilled.map((line) => (
              <li key={line.id} className="flex items-center justify-between gap-3 px-4 py-2 text-sm">
                <span className="min-w-0 truncate text-ink-2">{line.description}</span>
                <span className="tnum shrink-0 text-xs text-ink-3">
                  {quantity(line.remaining_quantity)} of {quantity(line.quantity)} remaining
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  )
}
