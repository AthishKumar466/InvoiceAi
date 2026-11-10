import { useMutation, useQuery } from "@tanstack/react-query"
import { AlertTriangle, CheckCircle2, Download, FileText, FileUp, Info, Loader2, Play, RefreshCw, ScanLine, X } from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useCallback, useRef, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { toast } from "sonner"
import { Card, CardHeader, PageHeader, Skeleton } from "@/components/shared/primitives"
import { Pill, StatusBadge } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { api, ApiError, uploadInvoice } from "@/lib/api"
import { dateShort, fileSize } from "@/lib/format"
import type { InvoiceStatus, InvoiceSummary, Sample } from "@/lib/types"
import { cn } from "@/lib/utils"

type Phase = "idle" | "checking" | "ready" | "uploading" | "starting"

async function sha256(file: File): Promise<string | null> {
  if (!crypto.subtle) return null
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer())
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("")
}

function SampleRow({ sample, onRun, busy }: { sample: Sample; onRun: (sample: Sample) => void; busy: boolean }) {
  return (
    <li className="flex items-center gap-2 px-4 py-2 sm:gap-3">
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-1.5 text-sm font-medium text-ink">
          <span className="truncate">{sample.title}</span>
          {sample.scanned && <ScanLine className="size-3.5 shrink-0 text-ink-3" aria-label="Scanned document" />}
        </p>
        <p className="truncate text-xs text-ink-3" title={sample.expected_reason}>
          {sample.expected_reason}
        </p>
      </div>
      <StatusBadge status={sample.expected_outcome as InvoiceStatus} className="hidden sm:inline-flex" />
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
  const input = useRef<HTMLInputElement>(null)
  const abort = useRef<(() => void) | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [dragging, setDragging] = useState(false)
  const [phase, setPhase] = useState<Phase>("idle")
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [duplicates, setDuplicates] = useState<InvoiceSummary[]>([])

  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 })
  const { data: samples, isLoading: samplesLoading } = useQuery({ queryKey: ["samples"], queryFn: api.samples, staleTime: Infinity })
  const maxMb = settings?.limits.max_upload_mb ?? 10

  const choose = useCallback(
    async (chosen: File | undefined) => {
      if (!chosen) return
      setError(null)
      setDuplicates([])
      setFile(null)
      if (!chosen.name.toLowerCase().endsWith(".pdf")) {
        setPhase("idle")
        setError(`${chosen.name} is not a PDF. Only PDF invoices can be processed.`)
        return
      }
      if (chosen.size > maxMb * 1024 * 1024) {
        setPhase("idle")
        setError(`${chosen.name} is ${fileSize(chosen.size)}, which is over the ${maxMb} MB limit.`)
        return
      }
      if (chosen.size === 0) {
        setPhase("idle")
        setError(`${chosen.name} is empty.`)
        return
      }
      setFile(chosen)
      setPhase("checking")
      try {
        const digest = await sha256(chosen)
        if (digest) {
          const result = await api.checkHash(digest)
          setDuplicates(result.matches)
        }
      } catch {
        // The server repeats this check during processing, so this is only an early warning.
      }
      setPhase("ready")
    },
    [maxMb],
  )

  const reset = () => {
    abort.current?.()
    abort.current = null
    setFile(null)
    setPhase("idle")
    setProgress(0)
    setError(null)
    setDuplicates([])
    if (input.current) input.current.value = ""
  }

  const submit = async () => {
    if (!file || phase !== "ready") return
    setPhase("uploading")
    setProgress(0)
    setError(null)
    const job = uploadInvoice(file, setProgress)
    abort.current = job.abort
    try {
      const { run_id } = await job.promise
      setPhase("starting")
      navigate(`/runs/${run_id}`, { state: { replay: true } })
    } catch (failure) {
      setPhase("ready")
      abort.current = null
      const message = failure instanceof ApiError ? failure.message : "The upload failed. Please try again."
      if (message !== "Upload cancelled.") {
        setError(message)
        toast.error("Upload failed", { description: message })
      }
    }
  }

  const sampleRun = useMutation({
    mutationFn: (sample: Sample) => api.processSample(sample.key),
    onSuccess: ({ run_id }) => navigate(`/runs/${run_id}`, { state: { replay: true } }),
    onError: (failure) => toast.error("Could not start", { description: failure.message }),
  })

  const busy = phase === "uploading" || phase === "starting"

  return (
    <>
      <PageHeader title="Upload invoice" description="Add a PDF and watch it move through the full pipeline." />
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-5">
        <div className="space-y-3 lg:col-span-3">
          <Card className="p-3">
            <input
              ref={input}
              type="file"
              accept="application/pdf,.pdf"
              className="sr-only"
              aria-label="Choose a PDF invoice"
              onChange={(event) => void choose(event.target.files?.[0])}
            />
            <AnimatePresence mode="wait" initial={false}>
              {!file ? (
                <motion.button
                  key="drop"
                  type="button"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.15 }}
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
                    void choose(event.dataTransfer.files[0])
                  }}
                  className={cn(
                    "flex h-[260px] w-full flex-col items-center justify-center rounded-md border border-dashed transition-all duration-200",
                    dragging ? "scale-[1.005] border-blue bg-blue-soft" : "border-line-strong bg-surface-muted hover:border-ink-4",
                  )}
                >
                  <motion.span
                    animate={dragging ? { y: -4 } : { y: 0 }}
                    className={cn(
                      "mb-3 flex size-11 items-center justify-center rounded-lg border bg-surface shadow-sm",
                      dragging ? "border-blue-line text-blue" : "text-ink-3",
                    )}
                  >
                    <FileUp className="size-5" aria-hidden />
                  </motion.span>
                  <span className="text-base font-medium text-ink">{dragging ? "Drop to add it" : "Drag a PDF invoice here"}</span>
                  <span className="mt-0.5 text-sm text-ink-3">
                    or <span className="font-medium text-blue">browse your files</span>
                  </span>
                  <span className="mt-3 text-xs text-ink-4">
                    PDF up to {maxMb} MB, {settings?.limits.max_pdf_pages ?? 20} pages at most
                  </span>
                </motion.button>
              ) : (
                <motion.div
                  key="file"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.18 }}
                  className="p-2"
                >
                  <div className="flex items-center gap-3 rounded-md border bg-surface-muted p-3">
                    <div className="flex size-10 shrink-0 items-center justify-center rounded-md border bg-surface text-ink-3">
                      <FileText className="size-5" aria-hidden />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-ink">{file.name}</p>
                      <p className="text-xs text-ink-3">{fileSize(file.size)} · PDF</p>
                    </div>
                    {!busy && (
                      <>
                        <Button variant="ghost" size="sm" onClick={() => input.current?.click()}>
                          <RefreshCw />
                          Replace
                        </Button>
                        <Button variant="ghost" size="icon-sm" aria-label="Remove file" onClick={reset}>
                          <X />
                        </Button>
                      </>
                    )}
                  </div>

                  <AnimatePresence>
                    {duplicates.length > 0 && (
                      <motion.div
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: "auto" }}
                        exit={{ opacity: 0, height: 0 }}
                        className="overflow-hidden"
                      >
                        <div className="mt-2.5 flex gap-2 rounded-md border border-warning-line bg-warning-soft p-3 text-sm text-warning-ink">
                          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
                          <div>
                            <p className="font-medium">This exact file has been submitted before</p>
                            <p className="mt-0.5">
                              It matches{" "}
                              <Link to={`/invoices/${duplicates[0].id}`} className="underline underline-offset-2">
                                {duplicates[0].invoice_number ?? duplicates[0].file_name}
                              </Link>
                              , submitted {dateShort(duplicates[0].submitted_at)}. If you continue, the duplicate check will
                              flag it.
                            </p>
                          </div>
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  {phase === "uploading" && (
                    <div className="mt-3" aria-live="polite">
                      <div className="mb-1 flex justify-between text-xs text-ink-3">
                        <span>Uploading</span>
                        <span className="tnum">{progress}%</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-sunken">
                        <motion.div
                          className="h-full rounded-full bg-blue"
                          animate={{ width: `${progress}%` }}
                          transition={{ duration: 0.15 }}
                        />
                      </div>
                    </div>
                  )}

                  <div className="mt-3 flex items-center justify-between gap-3">
                    <span className="flex items-center gap-1.5 text-xs text-ink-3">
                      {phase === "checking" && (
                        <>
                          <Loader2 className="size-3.5 animate-spin" aria-hidden />
                          Checking for an exact match
                        </>
                      )}
                      {phase === "ready" && duplicates.length === 0 && (
                        <>
                          <CheckCircle2 className="size-3.5 text-success" aria-hidden />
                          Ready to process
                        </>
                      )}
                    </span>
                    <div className="flex gap-2">
                      {phase === "uploading" && (
                        <Button variant="outline" size="sm" onClick={reset}>
                          Cancel
                        </Button>
                      )}
                      <Button size="sm" disabled={phase !== "ready"} onClick={submit}>
                        {busy ? <Loader2 className="animate-spin" /> : <FileUp />}
                        {busy ? "Sending" : duplicates.length ? "Process anyway" : "Process invoice"}
                      </Button>
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
            <AnimatePresence>
              {error && (
                <motion.p
                  role="alert"
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  className="overflow-hidden"
                >
                  <span className="mt-2.5 flex items-center gap-2 rounded-md border border-danger-line bg-danger-soft px-3 py-2 text-sm text-danger-ink">
                    <AlertTriangle className="size-4 shrink-0" aria-hidden />
                    {error}
                  </span>
                </motion.p>
              )}
            </AnimatePresence>
          </Card>

          <div className="flex gap-2.5 rounded-lg border border-line bg-surface-muted px-3.5 py-2.5 text-xs text-ink-3">
            <Info className="mt-px size-3.5 shrink-0" aria-hidden />
            <p>
              {settings?.ai.key_configured ? (
                <>
                  Document text is sent to Google Gemini to read the fields, and free-tier data may be used by Google to
                  improve its products. Use synthetic invoices only.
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

        <Card className="lg:col-span-2">
          <CardHeader
            title="Sample invoices"
            subtitle="Prepared scenarios, run through the same pipeline as an upload"
            actions={<Pill className="hidden sm:inline-flex">Expected result</Pill>}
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
              <SampleRow key={sample.key} sample={sample} busy={sampleRun.isPending} onRun={(item) => sampleRun.mutate(item)} />
            ))}
          </ul>
        </Card>
      </div>
    </>
  )
}
