import { useMutation, useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, Check, Loader2, X } from "lucide-react"
import { useEffect, useState } from "react"
import { useNavigate } from "react-router-dom"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import type { InvoiceDetail } from "@/lib/types"

function refresh(queryClient: ReturnType<typeof useQueryClient>) {
  for (const key of ["invoice", "invoices", "overview", "analytics", "exceptions", "exception-count", "audit", "purchase-orders", "purchase-order"]) {
    void queryClient.invalidateQueries({ queryKey: [key] })
  }
}

export function DecideDialog({
  invoice,
  action,
  onClose,
}: {
  invoice: InvoiceDetail
  action: "approve" | "reject" | null
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const [comment, setComment] = useState("")
  const [override, setOverride] = useState(false)
  const flagged = invoice.validation.filter((rule) => rule.outcome === "review")
  const needsOverride = action === "approve" && flagged.length > 0

  useEffect(() => {
    if (action) {
      setComment("")
      setOverride(false)
    }
  }, [action])

  const mutation = useMutation({
    mutationFn: () => api.review(invoice.id, action!, comment.trim(), override),
    onSuccess: () => {
      refresh(queryClient)
      toast.success(action === "approve" ? "Invoice approved for payment processing" : "Invoice rejected", {
        description: "Your decision is in the audit trail.",
      })
      onClose()
    },
  })

  useEffect(() => {
    if (!action) mutation.reset()
    // Reset only when the dialog closes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [action])

  const ready = comment.trim().length > 0 && (!needsOverride || override)

  return (
    <Dialog open={action !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{action === "approve" ? "Approve this invoice?" : "Reject this invoice?"}</DialogTitle>
          <DialogDescription>
            {action === "approve"
              ? "Approved means cleared for payment processing, and its value is taken from the purchase order. No payment is made here."
              : "A rejected invoice consumes nothing from the purchase order."}
          </DialogDescription>
        </DialogHeader>

        {needsOverride && (
          <div className="rounded-md border border-warning-line bg-warning-soft p-3 text-sm text-warning-ink">
            <p className="flex items-center gap-1.5 font-medium">
              <AlertTriangle className="size-4" aria-hidden />
              {flagged.length} check{flagged.length === 1 ? " is" : "s are"} still flagged
            </p>
            <ul className="mt-1 list-disc space-y-0.5 pl-5">
              {flagged.slice(0, 4).map((rule) => (
                <li key={rule.code}>{rule.name}</li>
              ))}
            </ul>
            <label className="mt-2.5 flex items-start gap-2 text-ink">
              <Checkbox
                className="mt-0.5"
                checked={override}
                onCheckedChange={(value) => setOverride(value === true)}
                aria-label="Override the flagged checks"
              />
              <span>I am overriding these checks. This is recorded as an override.</span>
            </label>
          </div>
        )}

        <div className="grid gap-1.5">
          <Label htmlFor="review-comment">Reason</Label>
          <Textarea
            id="review-comment"
            rows={3}
            maxLength={2000}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder={action === "approve" ? "Why is this safe to approve?" : "Why is this being rejected?"}
          />
        </div>

        {mutation.error && (
          <p role="alert" className="rounded-md border border-danger-line bg-danger-soft px-3 py-2 text-sm text-danger-ink">
            {mutation.error.message}
          </p>
        )}

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant={action === "reject" ? "destructive" : "default"}
            disabled={!ready || mutation.isPending}
            onClick={() => mutation.mutate()}
          >
            {mutation.isPending ? <Loader2 className="animate-spin" /> : action === "approve" ? <Check /> : <X />}
            {action === "approve" ? "Approve" : "Reject"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

const FIELDS: { name: string; label: string; type?: string; hint?: string }[] = [
  { name: "vendor_name", label: "Vendor name" },
  { name: "vendor_tax_id", label: "Vendor tax ID" },
  { name: "invoice_number", label: "Invoice number" },
  { name: "po_reference", label: "PO reference" },
  { name: "invoice_date", label: "Invoice date", type: "date" },
  { name: "due_date", label: "Due date", type: "date" },
  { name: "currency", label: "Currency" },
  { name: "subtotal", label: "Subtotal" },
  { name: "tax_total", label: "Tax" },
  { name: "total", label: "Total" },
]

function currentValues(invoice: InvoiceDetail): Record<string, string> {
  return {
    vendor_name: invoice.vendor_name_raw ?? "",
    vendor_tax_id: invoice.vendor_tax_id_raw ?? "",
    invoice_number: invoice.invoice_number ?? "",
    po_reference: invoice.po_reference ?? "",
    invoice_date: invoice.invoice_date ?? "",
    due_date: invoice.due_date ?? "",
    currency: invoice.currency ?? "",
    subtotal: invoice.subtotal ?? "",
    tax_total: invoice.tax_amount ?? "",
    total: invoice.total_amount ?? "",
  }
}

export function CorrectionSheet({
  invoice,
  open,
  onClose,
}: {
  invoice: InvoiceDetail
  open: boolean
  onClose: () => void
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [values, setValues] = useState<Record<string, string>>({})
  const [lines, setLines] = useState<Record<number, Record<string, string>>>({})
  const [comment, setComment] = useState("")

  useEffect(() => {
    if (open) {
      setValues(currentValues(invoice))
      setLines(
        Object.fromEntries(
          invoice.line_items.map((line) => [
            line.line_no,
            { quantity: line.quantity ?? "", unit_price: line.unit_price ?? "", line_total: line.line_total ?? "" },
          ]),
        ),
      )
      setComment("")
    }
  }, [open, invoice])

  const original = currentValues(invoice)
  const changedFields = Object.fromEntries(Object.entries(values).filter(([key, value]) => value !== original[key]))
  const changedLines = invoice.line_items.flatMap((line) => {
    const edited = lines[line.line_no]
    if (!edited) return []
    const before: Record<string, string> = {
      quantity: line.quantity ?? "",
      unit_price: line.unit_price ?? "",
      line_total: line.line_total ?? "",
    }
    const changes = Object.fromEntries(Object.entries(edited).filter(([key, value]) => value !== before[key]))
    return Object.keys(changes).length ? [{ line_no: line.line_no, ...changes }] : []
  })
  const changeCount = Object.keys(changedFields).length + changedLines.length

  const mutation = useMutation({
    mutationFn: () => api.correct(invoice.id, changedFields, changedLines, comment.trim() || undefined),
    onSuccess: ({ run_id }) => {
      refresh(queryClient)
      onClose()
      navigate(`/runs/${run_id}`, { state: { replay: true } })
    },
  })

  return (
    <Sheet open={open} onOpenChange={(next) => !next && onClose()}>
      <SheetContent className="w-full gap-0 sm:max-w-[520px]">
        <SheetHeader className="border-b">
          <SheetTitle>Correct extracted data</SheetTitle>
          <SheetDescription>
            Every change is recorded. The rules then run again, and a person still has to confirm the result.
          </SheetDescription>
        </SheetHeader>
        <div className="scroll-thin flex-1 space-y-5 overflow-y-auto p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {FIELDS.map((field) => (
              <div key={field.name} className="grid gap-1">
                <Label htmlFor={`fix-${field.name}`} className="text-xs text-ink-3">
                  {field.label}
                </Label>
                <Input
                  id={`fix-${field.name}`}
                  type={field.type ?? "text"}
                  value={values[field.name] ?? ""}
                  onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
                  className={values[field.name] !== original[field.name] ? "border-blue ring-1 ring-blue/25" : undefined}
                />
              </div>
            ))}
          </div>

          {invoice.line_items.length > 0 && (
            <div>
              <p className="mb-1.5 text-sm font-medium text-ink">Line items</p>
              <div className="space-y-2.5">
                {invoice.line_items.map((line) => (
                  <div key={line.line_no} className="rounded-md border p-2.5">
                    <p className="mb-1.5 truncate text-xs text-ink-2">
                      {line.line_no}. {line.description}
                    </p>
                    <div className="grid grid-cols-3 gap-2">
                      {(["quantity", "unit_price", "line_total"] as const).map((key) => (
                        <Input
                          key={key}
                          aria-label={`${key.replace("_", " ")} of line ${line.line_no}`}
                          value={lines[line.line_no]?.[key] ?? ""}
                          onChange={(event) =>
                            setLines({ ...lines, [line.line_no]: { ...lines[line.line_no], [key]: event.target.value } })
                          }
                          className="tnum h-8"
                        />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="grid gap-1.5">
            <Label htmlFor="fix-comment">Comment</Label>
            <Textarea
              id="fix-comment"
              rows={2}
              value={comment}
              maxLength={2000}
              onChange={(event) => setComment(event.target.value)}
              placeholder="Where did the correct value come from?"
            />
          </div>

          {mutation.error && (
            <p role="alert" className="rounded-md border border-danger-line bg-danger-soft px-3 py-2 text-sm text-danger-ink">
              {mutation.error.message}
            </p>
          )}
        </div>
        <SheetFooter className="flex-row items-center justify-between border-t">
          <span className="text-xs text-ink-3">
            {changeCount ? `${changeCount} change${changeCount === 1 ? "" : "s"}` : "No changes yet"}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button disabled={!changeCount || mutation.isPending} onClick={() => mutation.mutate()}>
              {mutation.isPending && <Loader2 className="animate-spin" />}
              Save and re-validate
            </Button>
          </div>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}
