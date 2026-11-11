import { useMutation } from "@tanstack/react-query"
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  RefreshCw,
  Sparkles,
  Upload,
  XCircle,
} from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useReviewer } from "@/hooks/useReviewer"
import { api, ApiError } from "@/lib/api"
import { fileSize } from "@/lib/format"
import type { Dataset, WorkbookPreview } from "@/lib/types"
import { cn } from "@/lib/utils"

const MAX_MB = 5

function SheetTile({ sheet }: { sheet: WorkbookPreview["sheets"][number] }) {
  const ok = sheet.error_count === 0 && sheet.row_count > 0
  return (
    <div
      className={cn(
        "rounded-md border px-3 py-2.5",
        ok ? "border-line bg-surface" : "border-danger-line bg-danger-soft/60",
      )}
    >
      <p className="flex items-center gap-1.5 text-xs font-medium text-ink-3">
        {ok ? (
          <CheckCircle2 className="size-3.5 text-success" aria-hidden />
        ) : (
          <XCircle className="size-3.5 text-danger" aria-hidden />
        )}
        {sheet.label}
      </p>
      <p className="tnum mt-0.5 text-lg font-semibold text-ink">{sheet.row_count}</p>
      <p className={cn("text-2xs", ok ? "text-ink-4" : "font-medium text-danger-ink")}>
        {ok ? `row${sheet.row_count === 1 ? "" : "s"} valid` : `${sheet.error_count || "No"} problem${sheet.error_count === 1 ? "" : "s"}`}
      </p>
    </div>
  )
}

/**
 * Turns an Excel workbook into a new procurement dataset. The file is validated in full
 * on the server first, and nothing is saved unless every row passes.
 */
export function DatasetUploadDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onCreated: (dataset: Dataset) => void
}) {
  const input = useRef<HTMLInputElement>(null)
  const { ensureReviewer } = useReviewer()
  const [file, setFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [preview, setPreview] = useState<WorkbookPreview | null>(null)
  const [name, setName] = useState("")
  const [nameError, setNameError] = useState<string | null>(null)
  const [fileError, setFileError] = useState<string | null>(null)

  const reset = () => {
    setFile(null)
    setPreview(null)
    setName("")
    setNameError(null)
    setFileError(null)
    if (input.current) input.current.value = ""
  }

  const check = useMutation({
    mutationFn: (chosen: File) => api.previewDataset(chosen),
    onSuccess: (result) => {
      setPreview(result)
      setName((current) => current || result.suggested_name)
    },
    onError: (failure) => setFileError(failure.message),
  })

  const create = useMutation({
    mutationFn: () => api.createDataset(file!, name.trim()),
    onSuccess: (result) => {
      if (result.dataset) {
        onCreated(result.dataset)
        onOpenChange(false)
        reset()
      }
    },
    onError: (failure) => {
      if (failure instanceof ApiError && failure.status === 422 && /name|exists/i.test(failure.message)) {
        setNameError(failure.message)
      } else {
        setFileError(failure.message)
      }
    },
  })

  const choose = (chosen: File | undefined) => {
    if (!chosen) return
    setFileError(null)
    setPreview(null)
    if (!chosen.name.toLowerCase().endsWith(".xlsx")) {
      setFile(null)
      setFileError(`${chosen.name} is not an Excel workbook. Save it as .xlsx and try again.`)
      return
    }
    if (chosen.size > MAX_MB * 1024 * 1024) {
      setFile(null)
      setFileError(`${chosen.name} is ${fileSize(chosen.size)}, over the ${MAX_MB} MB limit.`)
      return
    }
    setFile(chosen)
    check.mutate(chosen)
  }

  const submit = async () => {
    setNameError(null)
    if (!name.trim()) {
      setNameError("Give the dataset a name.")
      return
    }
    if (await ensureReviewer()) create.mutate()
  }

  const errors = preview?.errors ?? []
  const shown = errors.slice(0, 8)

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !create.isPending) reset()
        onOpenChange(next)
      }}
    >
      <DialogContent className="max-h-[92svh] gap-0 overflow-y-auto p-0 sm:max-w-[620px]">
        <DialogHeader className="border-b border-line px-5 pt-5 pb-4 text-left">
          <DialogTitle className="flex items-center gap-2">
            <FileSpreadsheet className="size-4.5 text-blue" aria-hidden />
            New dataset from a spreadsheet
          </DialogTitle>
          <DialogDescription>
            One Excel workbook with three sheets: Vendors, Purchase orders and PO lines. Every row is checked first,
            and nothing is saved unless the whole file passes.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 px-5 py-4">
          <input
            ref={input}
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="sr-only"
            aria-label="Choose an Excel workbook"
            onChange={(event) => choose(event.target.files?.[0])}
          />

          {!file ? (
            <button
              type="button"
              onClick={() => input.current?.click()}
              onDragEnter={(event) => {
                event.preventDefault()
                setDragging(true)
              }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault()
                setDragging(false)
                choose(event.dataTransfer.files[0])
              }}
              className={cn(
                "flex h-[150px] w-full flex-col items-center justify-center rounded-md border border-dashed transition-colors",
                dragging ? "border-blue bg-blue-soft" : "border-line-strong bg-surface-muted hover:border-ink-4",
              )}
            >
              <span className="mb-2 flex size-9 items-center justify-center rounded-md border bg-surface text-ink-3 shadow-sm">
                <Upload className="size-4" aria-hidden />
              </span>
              <span className="text-sm font-medium text-ink">{dragging ? "Drop the workbook" : "Drag an .xlsx file here"}</span>
              <span className="text-xs text-ink-3">
                or <span className="font-medium text-blue">browse</span>, up to {MAX_MB} MB
              </span>
            </button>
          ) : (
            <div className="flex items-center gap-3 rounded-md border bg-surface-muted p-2.5">
              <FileSpreadsheet className="size-5 shrink-0 text-success" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-ink">{file.name}</p>
                <p className="text-xs text-ink-3">{fileSize(file.size)}</p>
              </div>
              {check.isPending ? (
                <span className="flex items-center gap-1.5 text-xs text-ink-3">
                  <Loader2 className="size-3.5 animate-spin" aria-hidden />
                  Validating
                </span>
              ) : (
                <Button variant="ghost" size="sm" onClick={() => input.current?.click()} disabled={create.isPending}>
                  <RefreshCw />
                  Replace
                </Button>
              )}
            </div>
          )}

          {!file && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" asChild>
                <a href="/api/datasets/template" download>
                  <Download />
                  Blank template
                </a>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <a href="/api/datasets/sample" download>
                  <Sparkles />
                  Sample client workbook
                </a>
              </Button>
            </div>
          )}

          {fileError && (
            <p role="alert" className="flex items-start gap-2 rounded-md border border-danger-line bg-danger-soft px-3 py-2 text-sm text-danger-ink">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
              {fileError}
            </p>
          )}

          <AnimatePresence>
            {preview && (
              <motion.div
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                className="space-y-3"
                aria-live="polite"
              >
                <div className="grid grid-cols-3 gap-2">
                  {preview.sheets.map((sheet) => (
                    <SheetTile key={sheet.kind} sheet={sheet} />
                  ))}
                </div>

                {errors.length > 0 ? (
                  <div className="rounded-md border border-danger-line bg-danger-soft p-3 text-sm text-danger-ink">
                    <p className="flex items-center gap-1.5 font-medium">
                      <AlertTriangle className="size-4" aria-hidden />
                      {preview.error_total} problem{preview.error_total === 1 ? "" : "s"} to fix. Nothing will be saved.
                    </p>
                    <ul className="mt-1.5 space-y-0.5 text-xs">
                      {shown.map((item, index) => (
                        <li key={index}>
                          {(item.sheet || item.row > 0) && (
                            <span className="font-medium">
                              {[item.sheet, item.row > 0 ? `row ${item.row}` : null].filter(Boolean).join(", ")}:{" "}
                            </span>
                          )}
                          {item.message}
                        </li>
                      ))}
                      {preview.error_total > shown.length && <li>…and {preview.error_total - shown.length} more.</li>}
                    </ul>
                  </div>
                ) : (
                  <p className="flex items-center gap-2 rounded-md border border-success-line bg-success-soft px-3 py-2 text-sm text-success-ink">
                    <CheckCircle2 className="size-4 shrink-0" aria-hidden />
                    Every row is valid. Name the dataset to create it.
                  </p>
                )}

                {preview.warnings.length > 0 && (
                  <ul className="space-y-1">
                    {preview.warnings.slice(0, 4).map((item, index) => (
                      <li key={index} className="rounded-md border border-warning-line bg-warning-soft px-3 py-1.5 text-xs text-warning-ink">
                        {item.message}
                      </li>
                    ))}
                  </ul>
                )}

                {preview.valid && (
                  <div className="space-y-1.5">
                    <Label htmlFor="dataset-name">Dataset name</Label>
                    <Input
                      id="dataset-name"
                      value={name}
                      maxLength={120}
                      onChange={(event) => {
                        setName(event.target.value)
                        setNameError(null)
                      }}
                      placeholder="For example, Acme Retail"
                      aria-invalid={Boolean(nameError)}
                    />
                    {nameError ? (
                      <p className="text-xs text-danger-ink">{nameError}</p>
                    ) : (
                      <p className="text-xs text-ink-3">Usually the company whose vendors and POs these are.</p>
                    )}
                  </div>
                )}
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        <DialogFooter className="border-t border-line px-5 py-3.5">
          <Button variant="outline" size="sm" onClick={() => onOpenChange(false)} disabled={create.isPending}>
            Cancel
          </Button>
          <Button size="sm" onClick={submit} disabled={!preview?.valid || create.isPending}>
            {create.isPending && <Loader2 className="animate-spin" />}
            Create dataset
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
