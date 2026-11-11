import { AlertTriangle, CheckCircle2, CircleHelp, Database, PencilLine, XCircle } from "lucide-react"
import { ERROR_LABELS } from "@/components/run/model"
import { Card, CardHeader } from "@/components/shared/primitives"
import { MethodBadge, Pill, SourceBadge } from "@/components/shared/status"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { dateShort, duration, modelLabel, money, quantity } from "@/lib/format"
import type { EvidenceBlock, FieldEvidence, InvoiceDetail } from "@/lib/types"
import { cn } from "@/lib/utils"
import type { Highlight } from "./PdfViewer"

const EVIDENCE = {
  verified: { icon: CheckCircle2, className: "text-success", text: "Found on the page" },
  corrected: { icon: PencilLine, className: "text-blue", text: "Corrected by a reviewer" },
  weak: { icon: AlertTriangle, className: "text-warning", text: "Low OCR confidence" },
  not_found: { icon: XCircle, className: "text-danger", text: "Could not be found on the page" },
  missing: { icon: CircleHelp, className: "text-ink-4", text: "Not on the document, or unreadable" },
}

function EvidenceMark({ evidence, uncertain }: { evidence?: FieldEvidence; uncertain?: boolean }) {
  const item = uncertain && evidence?.status === "verified"
    ? { icon: AlertTriangle, className: "text-warning", text: "On the page, but the extractor marked it uncertain" }
    : EVIDENCE[evidence?.status ?? "missing"]
  const detail =
    evidence?.status === "weak" && evidence.ocr_confidence !== null ? ` (${Math.round(evidence.ocr_confidence)}%)` : ""
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex" tabIndex={0} aria-label={item.text + detail}>
          <item.icon className={cn("size-3.5", item.className)} aria-hidden />
        </span>
      </TooltipTrigger>
      <TooltipContent>
        {item.text}
        {detail}
      </TooltipContent>
    </Tooltip>
  )
}

function Field({
  label,
  value,
  name,
  evidence,
  onHighlight,
  active,
  uncertain,
}: {
  label: string
  value: React.ReactNode
  name: string
  evidence: EvidenceBlock | null
  onHighlight: (highlight: Highlight | null) => void
  active: boolean
  uncertain: boolean
}) {
  const item = evidence?.fields[name]
  const locatable = item?.page != null && item.bbox != null
  const toHighlight = () => (locatable ? { page: item.page!, bbox: item.bbox!, key: name } : null)
  const empty = value === null || value === undefined || value === "" || value === "—"
  const flagged = item?.status === "weak" || item?.status === "not_found" || item?.status === "missing"

  return (
    <button
      type="button"
      disabled={!locatable}
      onClick={() => onHighlight(active ? null : toHighlight())}
      onMouseEnter={() => locatable && onHighlight(toHighlight())}
      className={cn(
        "group flex w-full flex-col rounded-md border px-2.5 py-1.5 text-left transition-colors duration-150",
        active ? "border-blue-line bg-blue-soft" : "border-transparent",
        locatable && !active && "hover:bg-surface-muted",
        !locatable && "cursor-default",
      )}
    >
      <span className="flex items-center gap-1 text-xs text-ink-3">
        {label}
        <EvidenceMark evidence={item} uncertain={uncertain} />
      </span>
      <span
        className={cn(
          "truncate text-sm",
          empty ? (flagged ? "text-warning-ink italic" : "text-ink-4 italic") : "font-medium text-ink",
        )}
      >
        {empty ? "Not readable" : value}
      </span>
    </button>
  )
}

export function ExtractedDetails({
  invoice,
  highlight,
  onHighlight,
}: {
  invoice: InvoiceDetail
  highlight: Highlight | null
  onHighlight: (highlight: Highlight | null) => void
}) {
  const evidence = invoice.evidence
  const uncertain = (invoice.extraction?.uncertain_fields as string[] | undefined) ?? []
  const props = (name: string) => ({
    name,
    evidence,
    onHighlight,
    active: highlight?.key === name,
    uncertain: uncertain.includes(name),
  })
  return (
    <div className="space-y-3">
      <Card>
        <CardHeader title="Vendor and invoice" subtitle="Hover a field to find it on the document" />
        <div className="grid grid-cols-1 gap-x-1 px-1.5 pb-2 sm:grid-cols-2 2xl:grid-cols-3">
          <Field label="Vendor" value={invoice.vendor_name_raw} {...props("vendor_name")} />
          <Field label="Vendor tax ID" value={invoice.vendor_tax_id_raw} {...props("vendor_tax_id")} />
          <Field label="Invoice number" value={invoice.invoice_number} {...props("invoice_number")} />
          <Field label="Invoice date" value={invoice.invoice_date && dateShort(invoice.invoice_date)} {...props("invoice_date")} />
          <Field label="Due date" value={invoice.due_date && dateShort(invoice.due_date)} {...props("due_date")} />
          <Field label="PO reference" value={invoice.po_reference} {...props("po_reference")} />
          <Field label="Currency" value={invoice.currency} {...props("currency")} />
          <Field label="Subtotal" value={invoice.subtotal && money(invoice.subtotal, invoice.currency)} {...props("subtotal")} />
          <Field label="Tax" value={invoice.tax_amount && money(invoice.tax_amount, invoice.currency)} {...props("tax_total")} />
          <Field label="Total" value={invoice.total_amount && money(invoice.total_amount, invoice.currency)} {...props("total")} />
        </div>
      </Card>

      <Card>
        <CardHeader title="Line items" subtitle={`${invoice.line_items.length} read from the document`} />
        <div className="scroll-thin overflow-x-auto border-t">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-xs text-ink-3">
              <tr className="border-b text-left">
                <th className="py-2 pr-2 pl-4 font-medium">#</th>
                <th className="px-2 py-2 font-medium">Description</th>
                <th className="px-2 py-2 text-right font-medium">Qty</th>
                <th className="px-2 py-2 text-right font-medium">Unit price</th>
                <th className="py-2 pr-4 pl-2 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody>
              {invoice.line_items.map((line) => {
                const key = `line_items.${line.line_no}`
                const item = evidence?.fields[key]
                const locatable = item?.page != null && item.bbox != null
                return (
                  <tr
                    key={line.line_no}
                    onMouseEnter={() => locatable && onHighlight({ page: item.page!, bbox: item.bbox!, key })}
                    className={cn(
                      "border-b border-line transition-colors last:border-0",
                      highlight?.key === key ? "bg-blue-soft" : "hover:bg-surface-muted",
                    )}
                  >
                    <td className="tnum py-2 pr-2 pl-4 text-ink-3">{line.line_no}</td>
                    <td className="max-w-[320px] min-w-[180px] px-2 py-2">
                      <p className="truncate text-ink" title={line.description ?? undefined}>
                        {line.description ?? "—"}
                      </p>
                      {line.sku && <p className="font-mono text-2xs text-ink-3">{line.sku}</p>}
                    </td>
                    <td className="tnum px-2 py-2 text-right whitespace-nowrap">{quantity(line.quantity)}</td>
                    <td className="tnum px-2 py-2 text-right whitespace-nowrap">{money(line.unit_price, invoice.currency)}</td>
                    <td className="tnum py-2 pr-4 pl-2 text-right font-medium whitespace-nowrap">
                      {money(line.line_total, invoice.currency)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <ExtractionProvenance invoice={invoice} />
    </div>
  )
}

const BANDS = { high: "success", medium: "warning", low: "danger" } as const

function ExtractionProvenance({ invoice }: { invoice: InvoiceDetail }) {
  const evidence = invoice.evidence
  if (!evidence) return null
  return (
    <Card>
      <CardHeader title="How this was read" subtitle="The source of every value, and how far it can be trusted" />
      <div className="space-y-2.5 px-4 pb-3.5 text-sm">
        <div className="flex flex-wrap items-center gap-1.5">
          <SourceBadge source={invoice.extraction_source} model={invoice.extraction_model} />
          <MethodBadge method={invoice.extraction_method} />
          {invoice.dataset_name && <Pill icon={Database}>Checked against {invoice.dataset_name}</Pill>}
          {evidence.ocr_confidence !== null && <Pill>OCR {evidence.ocr_confidence}% mean</Pill>}
          <Pill tone={BANDS[evidence.band]}>
            Evidence score {evidence.score}
          </Pill>
        </div>
        {(evidence.ai_attempts?.length ?? 0) > 0 && (
          <ol className="space-y-1 rounded-md bg-surface-muted px-3 py-2 text-xs" aria-label="Requests made to Gemini">
            {evidence.ai_attempts!.map((attempt, index) => (
              <li key={index} className="flex items-center gap-2">
                {attempt.outcome === "ok" ? (
                  <CheckCircle2 className="size-3.5 shrink-0 text-success" aria-hidden />
                ) : (
                  <XCircle className="size-3.5 shrink-0 text-danger" aria-hidden />
                )}
                <span className="font-medium text-ink">{modelLabel(attempt.model)}</span>
                <span className="text-ink-4">{attempt.role === "main" ? "main model" : "backup model"}</span>
                <span className="ml-auto text-ink-2">
                  {attempt.outcome === "ok" ? "Read the fields" : (ERROR_LABELS[attempt.outcome] ?? "Failed")}
                  <span className="tnum text-ink-4"> · {duration(attempt.ms)}</span>
                </span>
              </li>
            ))}
          </ol>
        )}
        {evidence.fallback_reason && (
          <p className="text-ink-2">
            {evidence.fallback_reason} The local parser read this document instead. It uses layout rules, not AI.
          </p>
        )}
        <p className="text-xs text-ink-3">
          The evidence score is rule-based, not a probability. It starts at 100 and loses points when a value is missing,
          cannot be found on the page, or the invoice's own arithmetic does not reconcile.
          {evidence.deductions.length === 0 && " Nothing was deducted for this invoice."}
        </p>
        {evidence.deductions.length > 0 && (
          <ul className="space-y-0.5 text-xs text-ink-2">
            {evidence.deductions.map((item) => (
              <li key={item.reason} className="flex gap-2">
                <span className="tnum w-6 shrink-0 text-right font-medium">−{item.points}</span>
                {item.reason}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  )
}
