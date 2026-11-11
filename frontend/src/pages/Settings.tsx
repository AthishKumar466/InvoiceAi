import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { CheckCircle2, CircleSlash, Database, HardDrive, KeyRound, Loader2, RefreshCw, ScanText, ShieldCheck, Sparkles, TriangleAlert } from "lucide-react"
import { useState } from "react"
import { toast } from "sonner"
import { Card, CardHeader, ErrorState, KeyValue, Meter, PageHeader, Skeleton } from "@/components/shared/primitives"
import { Pill, type Tone } from "@/components/shared/status"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useReviewer } from "@/hooks/useReviewer"
import { api } from "@/lib/api"
import { dateTime } from "@/lib/format"

const AI_STATE: Record<string, { label: string; tone: Tone }> = {
  connected: { label: "Working", tone: "success" },
  configured: { label: "Key configured", tone: "info" },
  not_configured: { label: "No key configured", tone: "neutral" },
  disabled: { label: "Disabled", tone: "neutral" },
  error: { label: "Last call failed", tone: "warning" },
}

function ResetDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient()
  const mutation = useMutation({
    mutationFn: api.resetDemo,
    onSuccess: async (result) => {
      await queryClient.invalidateQueries()
      toast.success("Demo data rebuilt", { description: `${result.invoices} seed invoices were processed again.` })
      onClose()
    },
  })
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Reset the demo data?</DialogTitle>
          <DialogDescription>
            This deletes every live upload and review, then rebuilds the demonstration dataset. The audit log restarts with
            it. Use this to rehearse the demo from a clean state.
          </DialogDescription>
        </DialogHeader>
        {mutation.error && <p className="text-sm text-danger-ink">{mutation.error.message}</p>}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="destructive" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending && <Loader2 className="animate-spin" />}
            Reset demo data
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default function SettingsPage() {
  const { ensureReviewer } = useReviewer()
  const [resetting, setResetting] = useState(false)
  const { data, isLoading, isError, error, refetch } = useQuery({ queryKey: ["settings"], queryFn: api.settings })

  const test = useMutation({
    mutationFn: api.testAi,
    onSuccess: (result) => {
      if (result.ok) toast.success("Gemini connection works", { description: result.message })
      else toast.warning("Gemini is not available", { description: result.message })
    },
    onError: (failure) => toast.error("The test failed", { description: failure.message }),
  })

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2" aria-busy="true" aria-label="Loading settings">
        {Array.from({ length: 6 }, (_, index) => (
          <Skeleton key={index} className="h-48 rounded-lg" />
        ))}
      </div>
    )
  }
  if (isError || !data) {
    return (
      <Card>
        <ErrorState message={error?.message ?? "Settings could not be loaded."} onRetry={() => refetch()} />
      </Card>
    )
  }

  const { ai, usage, database, storage, ocr, limits, rules, security, application } = data
  const state = AI_STATE[ai.state]

  return (
    <>
      <PageHeader title="Settings" description="The state of this deployment. Secret values are never shown." />
      {application.ephemeral && (
        <p className="mb-3 flex items-center gap-2 rounded-lg border border-warning-line bg-warning-soft px-3.5 py-2.5 text-sm text-warning-ink">
          <TriangleAlert className="size-4 shrink-0" aria-hidden />
          This deployment keeps data on a temporary disk, so uploads and reviews are lost when the server restarts. Connect
          PostgreSQL with STORAGE_BACKEND=database for permanent storage.
        </p>
      )}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-1.5">
                <Sparkles className="size-3.5 text-ink-3" aria-hidden />
                AI provider
              </span>
            }
            actions={<Pill tone={state.tone}>{state.label}</Pill>}
          />
          <dl className="divide-y divide-line px-4 pb-1">
            <KeyValue label="Provider" value={ai.provider} />
            <KeyValue label="Model" value={ai.model} mono />
            {ai.backup_model && <KeyValue label="Backup model" value={ai.backup_model} mono />}
            <KeyValue label="API key" value={ai.key_configured ? "Configured" : "Not configured"} />
            <KeyValue label="Tier" value="Standard free tier" />
            <KeyValue label={ai.backup_model ? "If both unavailable" : "If unavailable"} value="Labelled local parser" />
          </dl>
          {ai.last_status_message && <p className="px-4 pb-2 text-xs text-warning-ink">{ai.last_status_message}</p>}
          <div className="px-4 pt-1 pb-3.5">
            <Button
              variant="outline"
              size="sm"
              disabled={!ai.key_configured || test.isPending}
              onClick={async () => (await ensureReviewer()) && test.mutate()}
            >
              {test.isPending ? <Loader2 className="animate-spin" /> : <RefreshCw />}
              Test connection
            </Button>
            {!ai.key_configured && (
              <p className="mt-2 text-xs text-ink-3">Set GEMINI_API_KEY on the server to enable AI extraction.</p>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-1.5">
                <KeyRound className="size-3.5 text-ink-3" aria-hidden />
                API usage today
              </span>
            }
          />
          <div className="px-4 pb-3.5">
            <p className="text-3xl font-semibold tracking-tight text-ink">
              {usage.calls_today}
              <span className="text-lg font-normal text-ink-3"> of {usage.daily_limit}</span>
            </p>
            <Meter
              value={usage.calls_today}
              max={usage.daily_limit}
              tone={usage.calls_today >= usage.daily_limit ? "danger" : "blue"}
              className="mt-2"
            />
            <dl className="mt-2 divide-y divide-line">
              <KeyValue label="Per-minute limit" value={`${usage.per_minute_limit} calls`} />
              <KeyValue label="Failed calls today" value={usage.failures_today} />
              <KeyValue label="Last call" value={usage.last_call_at ? dateTime(usage.last_call_at) : "None today"} />
              <KeyValue label="Cached documents" value={database.cached_extractions} />
            </dl>
            <p className="mt-1.5 text-xs text-ink-3">{usage.note}</p>
          </div>
        </Card>

        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-1.5">
                <Database className="size-3.5 text-ink-3" aria-hidden />
                Database
              </span>
            }
            actions={
              database.connected ? (
                <Pill tone="success" icon={CheckCircle2}>
                  Connected
                </Pill>
              ) : (
                <Pill tone="danger" icon={TriangleAlert}>
                  Unavailable
                </Pill>
              )
            }
          />
          <dl className="divide-y divide-line px-4 pb-2">
            <KeyValue label="Engine" value={database.dialect === "sqlite" ? "SQLite" : "PostgreSQL"} />
            <KeyValue label="Location" value={database.location} />
            <KeyValue label="Invoices" value={database.invoices} />
            <KeyValue label="Vendors" value={database.vendors} />
            <KeyValue label="Purchase orders" value={database.purchase_orders} />
          </dl>
        </Card>

        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-1.5">
                <HardDrive className="size-3.5 text-ink-3" aria-hidden />
                Application
              </span>
            }
          />
          <dl className="divide-y divide-line px-4 pb-2">
            <KeyValue label="Mode" value={<span className="capitalize">{application.mode}</span>} />
            <KeyValue label="Document storage" value={storage.location} />
            <KeyValue label="Maximum upload" value={`${limits.max_upload_mb} MB, ${limits.max_pdf_pages} pages`} />
            <KeyValue label="Upload rate limit" value={`${limits.uploads_per_minute} a minute, ${limits.uploads_per_day} a day`} />
            <KeyValue label="Default tolerance" value={`${Number(rules.default_tolerance_pct)}%`} />
          </dl>
          <p className="px-4 pb-3 text-xs text-ink-3">{rules.note}</p>
        </Card>

        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-1.5">
                <ScanText className="size-3.5 text-ink-3" aria-hidden />
                OCR
              </span>
            }
            actions={
              ocr.available ? (
                <Pill tone="success" icon={CheckCircle2}>
                  Available
                </Pill>
              ) : (
                <Pill tone="warning" icon={CircleSlash}>
                  Not installed
                </Pill>
              )
            }
          />
          <dl className="divide-y divide-line px-4 pb-2">
            <KeyValue label="Engine" value={ocr.version ?? "Tesseract"} />
            <KeyValue label="Used for" value="PDFs with no text layer" />
          </dl>
        </Card>

        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-1.5">
                <ShieldCheck className="size-3.5 text-ink-3" aria-hidden />
                Security
              </span>
            }
          />
          <div className="space-y-1.5 px-4 pb-3.5 text-sm text-ink-2">
            <p>
              <span className="font-medium text-ink">Access: </span>
              {security.access_control ? "Protected by a shared password." : "Open, because no shared password is set."}
            </p>
            <p>
              <span className="font-medium text-ink">Secrets: </span>
              {security.secrets}
            </p>
            <p>
              <span className="font-medium text-ink">Audit: </span>
              {security.audit}
            </p>
            <p>
              <span className="font-medium text-ink">Privacy: </span>
              {security.privacy}
            </p>
          </div>
        </Card>

        {application.demo_reset_allowed && (
          <Card className="md:col-span-2 xl:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <div>
                <h2 className="text-sm font-semibold">Demo environment</h2>
                <p className="text-sm text-ink-3">Rebuild the demonstration data to rehearse from a clean state.</p>
              </div>
              <Button variant="outline" size="sm" onClick={async () => (await ensureReviewer()) && setResetting(true)}>
                Reset demo data
              </Button>
            </div>
          </Card>
        )}
      </div>
      <ResetDialog open={resetting} onClose={() => setResetting(false)} />
    </>
  )
}
