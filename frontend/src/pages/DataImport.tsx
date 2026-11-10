import { useMutation, useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Loader2, Upload, X } from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useRef, useState } from "react"
import { toast } from "sonner"
import { Card, CardHeader, PageHeader, SegmentedControl } from "@/components/shared/primitives"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useReviewer } from "@/hooks/useReviewer"
import { api } from "@/lib/api"
import { fileSize } from "@/lib/format"
import type { ImportPreview } from "@/lib/types"
import { cn } from "@/lib/utils"

type Kind = "vendors" | "purchase_orders" | "po_line_items"

const KINDS: { value: Kind; label: string; order: string }[] = [
  { value: "vendors", label: "Vendors", order: "Import vendors first, since POs refer to them." },
  { value: "purchase_orders", label: "Purchase orders", order: "Each PO must refer to a vendor that already exists." },
  { value: "po_line_items", label: "PO line items", order: "Each line must refer to a PO that already exists." },
]

function display(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—"
  if (Array.isArray(value)) return value.join(", ")
  return String(value)
}

export default function DataImportPage() {
  const input = useRef<HTMLInputElement>(null)
  const queryClient = useQueryClient()
  const { ensureReviewer } = useReviewer()
  const [kind, setKind] = useState<Kind>("vendors")
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)

  const previewMutation = useMutation({
    mutationFn: (chosen: File) => api.importPreview(kind, chosen),
    onSuccess: setPreview,
    onError: (failure) => toast.error("Could not read that file", { description: failure.message }),
  })

  const commitMutation = useMutation({
    mutationFn: () => api.importCommit(kind, file!),
    onSuccess: (result) => {
      setPreview(result)
      if (result.committed) {
        toast.success(`${result.row_count} records imported`)
        for (const key of ["vendors", "purchase-orders", "audit", "settings"]) {
          void queryClient.invalidateQueries({ queryKey: [key] })
        }
      } else {
        toast.warning("Nothing was imported", { description: "The data changed. Review the errors below." })
      }
    },
    onError: (failure) => toast.error("Import failed", { description: failure.message }),
  })

  const reset = () => {
    setFile(null)
    setPreview(null)
    if (input.current) input.current.value = ""
  }

  const choose = (chosen: File | undefined) => {
    if (!chosen) return
    setFile(chosen)
    setPreview(null)
    previewMutation.mutate(chosen)
  }

  const columns = preview?.rows[0] ? Object.keys(preview.rows[0]).filter((key) => key !== "po_id") : []
  const current = KINDS.find((item) => item.value === kind)!

  return (
    <>
      <PageHeader
        title="Data import"
        description="Bring procurement records in from a spreadsheet. Nothing is saved until you have reviewed a preview."
      />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Card>
          <CardHeader title="1. Choose what to import" />
          <div className="space-y-3 px-4 pb-4">
            <SegmentedControl
              size="sm"
              label="Record type"
              value={kind}
              onChange={(value) => {
                setKind(value)
                reset()
              }}
              options={KINDS.map(({ value, label }) => ({ value, label }))}
            />
            <p className="text-xs text-ink-3">{current.order}</p>
            <Button variant="outline" size="sm" asChild className="w-full">
              <a href={`/api/procurement/templates/${kind}`} download>
                <Download />
                Download CSV template
              </a>
            </Button>
            <div className="border-t pt-3">
              <p className="mb-2 text-sm font-semibold text-ink">2. Upload your CSV</p>
              <input
                ref={input}
                type="file"
                accept=".csv,text/csv"
                className="sr-only"
                aria-label="Choose a CSV file"
                onChange={(event) => choose(event.target.files?.[0])}
              />
              {file ? (
                <div className="flex items-center gap-2 rounded-md border bg-surface-muted p-2">
                  <FileSpreadsheet className="size-4 shrink-0 text-ink-3" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{file.name}</p>
                    <p className="text-xs text-ink-3">{fileSize(file.size)}</p>
                  </div>
                  <Button variant="ghost" size="icon-xs" aria-label="Remove file" onClick={reset}>
                    <X />
                  </Button>
                </div>
              ) : (
                <Button size="sm" className="w-full" onClick={() => input.current?.click()}>
                  <Upload />
                  Choose a CSV file
                </Button>
              )}
            </div>
          </div>
        </Card>

        <Card className="min-w-0">
          <CardHeader
            title="3. Review and import"
            subtitle={preview ? `${preview.row_count} rows read` : "A preview appears here"}
            actions={
              preview &&
              !preview.committed && (
                <Button
                  size="sm"
                  disabled={!preview.valid || commitMutation.isPending}
                  onClick={async () => {
                    if (await ensureReviewer()) commitMutation.mutate()
                  }}
                >
                  {commitMutation.isPending && <Loader2 className="animate-spin" />}
                  Import {preview.row_count} record{preview.row_count === 1 ? "" : "s"}
                </Button>
              )
            }
          />
          {previewMutation.isPending && (
            <p className="flex items-center gap-2 px-4 pb-4 text-sm text-ink-3">
              <Loader2 className="size-4 animate-spin" aria-hidden />
              Validating
            </p>
          )}
          {!preview && !previewMutation.isPending && (
            <p className="px-4 pb-8 text-sm text-ink-3">
              Every row is checked for required fields, valid values, duplicates and links to existing records. If any row
              fails, the whole file is held back, so a bad file cannot leave the data half changed.
            </p>
          )}
          <AnimatePresence>
            {preview && (
              <motion.div initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} className="space-y-3 px-4 pb-4">
                {preview.committed && (
                  <p className="flex items-center gap-2 rounded-md border border-success-line bg-success-soft px-3 py-2 text-sm text-success-ink">
                    <CheckCircle2 className="size-4 shrink-0" aria-hidden />
                    {preview.row_count} records were imported in one transaction.
                  </p>
                )}
                {!preview.committed && preview.valid && (
                  <p className="flex items-center gap-2 rounded-md border border-success-line bg-success-soft px-3 py-2 text-sm text-success-ink">
                    <CheckCircle2 className="size-4 shrink-0" aria-hidden />
                    All {preview.row_count} rows are valid and ready to import.
                  </p>
                )}
                {preview.errors.length > 0 && (
                  <div className="rounded-md border border-danger-line bg-danger-soft p-3 text-sm text-danger-ink">
                    <p className="flex items-center gap-1.5 font-medium">
                      <AlertTriangle className="size-4" aria-hidden />
                      {preview.errors.length} problem{preview.errors.length === 1 ? "" : "s"} to fix. Nothing was imported.
                    </p>
                    <ul className="mt-1.5 space-y-0.5">
                      {preview.errors.slice(0, 12).map((item, index) => (
                        <li key={index}>
                          {item.row > 0 && <span className="font-medium">Row {item.row}: </span>}
                          {item.message}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {preview.warnings.map((item, index) => (
                  <p key={index} className="rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-sm text-warning-ink">
                    {item.message}
                  </p>
                ))}
                {columns.length > 0 && (
                  <div className={cn("rounded-md border", preview.errors.length > 0 && "opacity-80")}>
                    <Table>
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          {columns.map((column) => (
                            <TableHead key={column}>{column.replace(/_/g, " ")}</TableHead>
                          ))}
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {preview.rows.slice(0, 25).map((row, index) => (
                          <TableRow key={index}>
                            {columns.map((column) => (
                              <TableCell key={column} className="max-w-[200px] truncate text-ink-2">
                                {display(row[column])}
                              </TableCell>
                            ))}
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </motion.div>
            )}
          </AnimatePresence>
        </Card>
      </div>
    </>
  )
}
