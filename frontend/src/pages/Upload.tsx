import { useMutation, useQuery } from "@tanstack/react-query"
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  FileUp,
  Info,
  Loader2,
  Play,
  ScanLine,
  X,
} from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useCallback, useRef, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { toast } from "sonner"
import { BatchBoard } from "@/components/datasets/BatchBoard"
import { Card, CardHeader, PageHeader, Skeleton } from "@/components/shared/primitives"
import { Pill, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useDataset } from "@/hooks/useDataset"
import { api, ApiError, uploadInvoice } from "@/lib/api"
import { dateShort, fileSize } from "@/lib/format"
import type { InvoiceStatus, InvoiceSummary, Sample } from "@/lib/types"
import { cn } from "@/lib/utils"

// Matches the server's per-minute upload limit, so a batch is never refused halfway.
const MAX_BATCH = 12

interface Item {
  id: string
  file: File
  state: "checking" | "ready" | "error" | "sending" | "sent"
  error?: string
  duplicate?: InvoiceSummary
}

async function sha256(file: File): Promise<string | null> {
  if (!crypto.subtle) return null
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer())
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("")
}

function StepBadge({ number, done }: { number: number; done?: boolean }) {
  return (
    <span
      className={cn(
        "flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
        done ? "bg-success text-white" : "bg-ink text-white",
      )}
    >
      {done ? <CheckCircle2 className="size-3.5" aria-hidden /> : number}
    </span>
  )
}

/** Step 1: whose procurement data the invoices will be checked against. */
function DatasetStep() {
  const { datasets, current, select, openUpload } = useDataset()
  return (
    <Card>
      <div className="flex items-start gap-3 px-4 pt-4 pb-3">
        <StepBadge number={1} done={Boolean(current)} />
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-ink">Choose the procurement data</h2>
          <p className="text-xs text-ink-3">
            Invoices are checked against one company&apos;s vendor master and purchase orders. Upload your own spreadsheet
            to check against your data.
          </p>
        </div>
      </div>
      <div className="space-y-3 px-4 pb-4">
        {current ? (
          <div className="flex flex-wrap items-center gap-3 rounded-md border border-blue-line bg-blue-soft/50 p-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-surface text-blue shadow-xs ring-1 ring-blue-line">
              <Database className="size-4" aria-hidden />
            </span>
            <div className="min-w-[160px] flex-1">
              <p className="flex items-center gap-1.5 text-sm font-semibold text-ink">
                {current.name}
                {current.source === "demo" && <Pill className="h-[18px] px-1 text-2xs">Demo</Pill>}
              </p>
              <p className="tnum text-xs text-ink-3">
                {current.vendors} vendors · {current.purchase_orders} purchase orders · {current.po_lines} PO lines
                {current.file_name && <span className="text-ink-4"> · from {current.file_name}</span>}
              </p>
            </div>
            <div className="flex w-full flex-wrap gap-2 sm:w-auto">
              <Select value={String(current.id)} onValueChange={(value) => select(Number(value))}>
                <SelectTrigger size="sm" className="h-8 min-w-[150px] flex-1 bg-surface sm:flex-none" aria-label="Switch dataset">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {datasets?.map((dataset) => (
                    <SelectItem key={dataset.id} value={String(dataset.id)}>
                      {dataset.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button size="sm" variant="outline" className="bg-surface" onClick={openUpload}>
                <FileSpreadsheet />
                Upload a spreadsheet
              </Button>
            </div>
          </div>
        ) : (
          <Skeleton className="h-[62px] rounded-md" />
        )}
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
          <span>One Excel workbook: Vendors, Purchase orders and PO lines.</span>
          <a href="/api/datasets/template" download className="inline-flex items-center gap-1 font-medium text-blue hover:underline">
            <Download className="size-3" aria-hidden />
            Template
          </a>
          <a href="/api/datasets/sample" download className="inline-flex items-center gap-1 font-medium text-blue hover:underline">
            <Download className="size-3" aria-hidden />
            Sample client workbook
          </a>
        </p>
      </div>
    </Card>
  )
}

function ItemRow({ item, onRemove, busy }: { item: Item; onRemove: () => void; busy: boolean }) {
  return (
    <motion.li
      layout
      initial={{ opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, height: 0 }}
      className="flex items-start gap-3 px-3 py-2"
    >
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md border bg-surface text-ink-3">
        <FileText className="size-4" aria-hidden />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium text-ink">{item.file.name}</span>
        <span className="flex flex-wrap items-center gap-1.5 text-xs text-ink-3">
          {fileSize(item.file.size)}
          {item.state === "checking" && (
            <span className="flex items-center gap-1">
              <Loader2 className="size-3 animate-spin" aria-hidden />
              Checking for an exact match
            </span>
          )}
          {item.state === "ready" && !item.duplicate && (
            <span className="flex items-center gap-1 text-success-ink">
              <CheckCircle2 className="size-3" aria-hidden />
              Ready
            </span>
          )}
          {item.state === "sending" && (
            <span className="flex items-center gap-1 text-blue">
              <Loader2 className="size-3 animate-spin" aria-hidden />
              Sending
            </span>
          )}
          {item.state === "sent" && <span className="text-success-ink">Sent</span>}
        </span>
        {item.duplicate && item.state === "ready" && (
          <span className="mt-1 flex items-start gap-1.5 rounded-sm bg-warning-soft px-2 py-1 text-xs text-warning-ink">
            <AlertTriangle className="mt-px size-3 shrink-0" aria-hidden />
            <span>
              This exact file was submitted before as{" "}
              <Link to={`/invoices/${item.duplicate.id}`} className="font-medium underline underline-offset-2">
                {item.duplicate.invoice_number ?? item.duplicate.file_name}
              </Link>{" "}
              on {dateShort(item.duplicate.submitted_at)}. The duplicate check will flag it.
            </span>
          </span>
        )}
        {item.error && <span className="mt-0.5 block text-xs font-medium text-danger-ink">{item.error}</span>}
      </span>
      {!busy && (
        <Button variant="ghost" size="icon-xs" aria-label={`Remove ${item.file.name}`} onClick={onRemove}>
          <X />
        </Button>
      )}
    </motion.li>
  )
}

function SampleRow({ sample, onRun, busy, showExpected }: { sample: Sample; onRun: (sample: Sample) => void; busy: boolean; showExpected: boolean }) {
  return (
    <li className="flex items-center gap-2 px-4 py-2 sm:gap-3">
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-1.5 text-sm font-medium text-ink">
          <span className="truncate">{sample.title}</span>
          {sample.scanned && <ScanLine className="size-3.5 shrink-0 text-ink-3" aria-label="Scanned document" />}
        </p>
        <p className="truncate text-xs text-ink-3" title={sample.expected_reason}>
          {showExpected ? sample.expected_reason : sample.file_name}
        </p>
      </div>
      {showExpected && <StatusBadge status={sample.expected_outcome as InvoiceStatus} className="hidden sm:inline-flex" />}
      <Button variant="ghost" size="icon-sm" asChild aria-label={`Download ${sample.file_name}`} className="hidden sm:inline-flex">
        <a href={`/api/invoices/samples/${sample.key}/file`} download>
          <Download />
        </a>
      </Button>
      <Button variant="outline" size="sm" disabled={busy} onClick={() => onRun(sample)}>
        <Play />
        Run
      </Button>
    </li>
  )
}

export default function UploadPage() {
  const navigate = useNavigate()
  const { current } = useDataset()
  const input = useRef<HTMLInputElement>(null)
  const [items, setItems] = useState<Item[]>([])
  const [dragging, setDragging] = useState(false)
  const [sending, setSending] = useState(false)
  const [progress, setProgress] = useState<{ index: number; percent: number } | null>(null)
  const [batch, setBatch] = useState<string[] | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 })
  const { data: samples, isLoading: samplesLoading } = useQuery({ queryKey: ["samples"], queryFn: api.samples, staleTime: Infinity })
  const maxMb = settings?.limits.max_upload_mb ?? 10
  const isDemo = current?.source === "demo"

  const update = (id: string, change: Partial<Item>) =>
    setItems((list) => list.map((item) => (item.id === id ? { ...item, ...change } : item)))

  const choose = useCallback(
    async (chosen: FileList | File[] | null | undefined) => {
      if (!chosen?.length) return
      setNotice(null)
      setBatch(null)
      const incoming = Array.from(chosen)
      const room = MAX_BATCH - items.length
      if (incoming.length > room) {
        setNotice(`Up to ${MAX_BATCH} invoices at a time. The first ${Math.max(room, 0)} were added.`)
      }
      const added: Item[] = incoming.slice(0, Math.max(room, 0)).map((file) => {
        const id = `${file.name}-${file.size}-${file.lastModified}-${Math.random().toString(36).slice(2, 7)}`
        if (!file.name.toLowerCase().endsWith(".pdf")) return { id, file, state: "error", error: "Not a PDF. Only PDF invoices can be processed." }
        if (file.size === 0) return { id, file, state: "error", error: "This file is empty." }
        if (file.size > maxMb * 1024 * 1024) return { id, file, state: "error", error: `Over the ${maxMb} MB limit.` }
        return { id, file, state: "checking" }
      })
      setItems((list) => [...list, ...added])
      for (const item of added.filter((entry) => entry.state === "checking")) {
        try {
          const digest = await sha256(item.file)
          const result = digest ? await api.checkHash(digest) : { matches: [] }
          update(item.id, { state: "ready", duplicate: result.matches[0] })
        } catch {
          // The server repeats this check during processing, so this is only an early warning.
          update(item.id, { state: "ready" })
        }
      }
    },
    [items.length, maxMb],
  )

  const ready = items.filter((item) => item.state === "ready")

  const submit = async () => {
    if (!ready.length || sending) return
    setSending(true)
    setNotice(null)
    const runs: string[] = []
    for (const [index, item] of ready.entries()) {
      update(item.id, { state: "sending" })
      setProgress({ index, percent: 0 })
      try {
        const { run_id } = await uploadInvoice(item.file, (percent) => setProgress({ index, percent })).promise
        runs.push(run_id)
        update(item.id, { state: "sent" })
      } catch (failure) {
        const message = failure instanceof ApiError ? failure.message : "The upload failed. Please try again."
        update(item.id, { state: "error", error: message })
        if (failure instanceof ApiError && failure.status === 429) break
      }
    }
    setSending(false)
    setProgress(null)
    if (runs.length === 1 && ready.length === 1) {
      navigate(`/runs/${runs[0]}`, { state: { replay: true } })
      return
    }
    if (runs.length > 0) {
      setBatch(runs)
      setItems((list) => list.filter((item) => item.state === "error"))
      toast.success(`${runs.length} invoice${runs.length === 1 ? "" : "s"} sent for processing`)
    }
  }

  const sampleRun = useMutation({
    mutationFn: (sample: Sample) => api.processSample(sample.key),
    onSuccess: ({ run_id }) => navigate(`/runs/${run_id}`, { state: { replay: true } }),
    onError: (failure) => toast.error("Could not start", { description: failure.message }),
  })

  return (
    <>
      <PageHeader
        title="Upload invoices"
        description="Choose whose procurement data to check against, add PDFs, and watch each one move through the pipeline."
      />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-5">
        <div className="space-y-3 lg:col-span-3">
          <DatasetStep />

          <Card>
            <div className="flex items-start gap-3 px-4 pt-4 pb-3">
              <StepBadge number={2} />
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-ink">Add invoices</h2>
                <p className="text-xs text-ink-3">
                  {current ? (
                    <>
                      Each PDF is checked against <span className="font-medium text-ink-2">{current.name}</span>. Up to{" "}
                      {MAX_BATCH} at a time.
                    </>
                  ) : (
                    "Loading the procurement data"
                  )}
                </p>
              </div>
            </div>
            <div className="px-3 pb-3">
              <input
                ref={input}
                type="file"
                multiple
                accept="application/pdf,.pdf"
                className="sr-only"
                aria-label="Choose PDF invoices"
                onChange={(event) => {
                  void choose(event.target.files)
                  event.target.value = ""
                }}
              />
              <button
                type="button"
                onClick={() => input.current?.click()}
                disabled={sending}
                onDragEnter={(event) => {
                  event.preventDefault()
                  setDragging(true)
                }}
                onDragOver={(event) => event.preventDefault()}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault()
                  setDragging(false)
                  void choose(event.dataTransfer.files)
                }}
                className={cn(
                  "flex w-full flex-col items-center justify-center rounded-md border border-dashed transition-all duration-200",
                  items.length ? "h-[96px]" : "h-[200px]",
                  dragging ? "scale-[1.005] border-blue bg-blue-soft" : "border-line-strong bg-surface-muted hover:border-ink-4",
                )}
              >
                <motion.span
                  animate={dragging ? { y: -4 } : { y: 0 }}
                  className={cn(
                    "mb-2 flex size-10 items-center justify-center rounded-lg border bg-surface shadow-sm",
                    dragging ? "border-blue-line text-blue" : "text-ink-3",
                    items.length > 0 && "hidden",
                  )}
                >
                  <FileUp className="size-5" aria-hidden />
                </motion.span>
                <span className="text-base font-medium text-ink">
                  {dragging ? "Drop to add them" : items.length ? "Add more PDFs" : "Drag PDF invoices here"}
                </span>
                <span className="mt-0.5 text-sm text-ink-3">
                  or <span className="font-medium text-blue">browse your files</span>
                </span>
                {!items.length && (
                  <span className="mt-2 text-xs text-ink-4">
                    PDF up to {maxMb} MB, {settings?.limits.max_pdf_pages ?? 20} pages at most
                  </span>
                )}
              </button>

              {items.length > 0 && (
                <ul className="mt-2 divide-y divide-line rounded-md border" aria-label="Invoices to process">
                  <AnimatePresence initial={false}>
                    {items.map((item) => (
                      <ItemRow
                        key={item.id}
                        item={item}
                        busy={sending}
                        onRemove={() => setItems((list) => list.filter((entry) => entry.id !== item.id))}
                      />
                    ))}
                  </AnimatePresence>
                </ul>
              )}

              {progress && (
                <div className="mt-3" aria-live="polite">
                  <div className="mb-1 flex justify-between text-xs text-ink-3">
                    <span>
                      Uploading {progress.index + 1} of {ready.length || progress.index + 1}
                    </span>
                    <span className="tnum">{progress.percent}%</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-sunken">
                    <motion.div
                      className="h-full rounded-full bg-blue"
                      animate={{ width: `${progress.percent}%` }}
                      transition={{ duration: 0.15 }}
                    />
                  </div>
                </div>
              )}

              {notice && (
                <p role="status" className="mt-2.5 flex items-center gap-2 rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-sm text-warning-ink">
                  <AlertTriangle className="size-4 shrink-0" aria-hidden />
                  {notice}
                </p>
              )}

              {items.length > 0 && (
                <div className="mt-3 flex items-center justify-between gap-3">
                  <Button variant="ghost" size="sm" onClick={() => setItems([])} disabled={sending}>
                    Clear
                  </Button>
                  <Button size="sm" disabled={!ready.length || sending || !current} onClick={submit}>
                    {sending ? <Loader2 className="animate-spin" /> : <FileUp />}
                    {sending
                      ? "Sending"
                      : ready.length > 1
                        ? `Process ${ready.length} invoices`
                        : ready.some((item) => item.duplicate)
                          ? "Process anyway"
                          : "Process invoice"}
                  </Button>
                </div>
              )}
            </div>
          </Card>

          {batch && <BatchBoard runIds={batch} />}

          <div className="flex gap-2.5 rounded-lg border border-line bg-surface-muted px-3.5 py-2.5 text-xs text-ink-3">
            <Info className="mt-px size-3.5 shrink-0" aria-hidden />
            <p>
              {settings?.ai.key_configured ? (
                <>
                  Document text is sent to Google Gemini to read the fields, and free-tier data may be used by Google to
                  improve its products. Use synthetic invoices only. Procurement data is never sent to Gemini.
                </>
              ) : (
                <>
                  Gemini is not configured, so documents are read by the local parser and stay on this server. Results are
                  labelled as local.
                </>
              )}
            </p>
          </div>
        </div>

        <Card className="self-start lg:col-span-2">
          <CardHeader
            title="Sample invoices"
            subtitle={
              current && !isDemo
                ? `Checked against ${current.name}, so results can differ from the demo company`
                : "Prepared scenarios, run through the same pipeline as an upload"
            }
            actions={isDemo ? <Pill className="hidden sm:inline-flex">Expected result</Pill> : undefined}
          />
          {samplesLoading && (
            <div className="space-y-2 p-4">
              {Array.from({ length: 6 }, (_, index) => (
                <Skeleton key={index} className="h-9" />
              ))}
            </div>
          )}
          <ul className="divide-y divide-line border-t">
            {samples?.items.map((sample) => (
              <SampleRow
                key={sample.key}
                sample={sample}
                busy={sampleRun.isPending}
                showExpected={isDemo}
                onRun={(item) => sampleRun.mutate(item)}
              />
            ))}
          </ul>
        </Card>
      </div>
    </>
  )
}
