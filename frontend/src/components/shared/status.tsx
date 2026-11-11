import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock3,
  Cpu,
  Database,
  FileScan,
  FileText,
  FlaskConical,
  Loader2,
  MinusCircle,
  Sparkles,
  XCircle,
  type LucideIcon,
} from "lucide-react"
import { modelLabel } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { InvoiceStatus, RuleOutcome } from "@/lib/types"

const TONES = {
  success: "border-success-line bg-success-soft text-success-ink",
  warning: "border-warning-line bg-warning-soft text-warning-ink",
  danger: "border-danger-line bg-danger-soft text-danger-ink",
  info: "border-blue-line bg-blue-soft text-blue-ink",
  neutral: "border-line bg-sunken text-ink-2",
} as const

export type Tone = keyof typeof TONES

export function Pill({
  tone = "neutral",
  icon: Icon,
  children,
  className,
  spin,
}: {
  tone?: Tone
  icon?: LucideIcon
  children: React.ReactNode
  className?: string
  spin?: boolean
}) {
  return (
    <span
      className={cn(
        "inline-flex h-[22px] items-center gap-1 rounded-sm border px-1.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
        className,
      )}
    >
      {Icon && <Icon className={cn("size-3", spin && "animate-spin")} strokeWidth={2.25} aria-hidden />}
      {children}
    </span>
  )
}

const STATUS: Record<InvoiceStatus, { label: string; tone: Tone; icon: LucideIcon; spin?: boolean }> = {
  APPROVED: { label: "Approved", tone: "success", icon: CheckCircle2 },
  NEEDS_REVIEW: { label: "Needs review", tone: "warning", icon: AlertTriangle },
  REJECTED: { label: "Rejected", tone: "danger", icon: XCircle },
  PROCESSING: { label: "Processing", tone: "info", icon: Loader2, spin: true },
  RECEIVED: { label: "Received", tone: "neutral", icon: Clock3 },
  FAILED: { label: "Failed", tone: "neutral", icon: Ban },
}

export function StatusBadge({ status, className }: { status: InvoiceStatus; className?: string }) {
  const item = STATUS[status]
  return (
    <Pill tone={item.tone} icon={item.icon} spin={item.spin} className={className}>
      {item.label}
    </Pill>
  )
}

const SOURCE: Record<string, { label: string; tone: Tone; icon: LucideIcon; hint: string }> = {
  gemini: { label: "Gemini", tone: "info", icon: Sparkles, hint: "Fields read by Gemini" },
  cache: { label: "Cached Gemini", tone: "info", icon: Database, hint: "A stored Gemini result for this exact file" },
  local: { label: "Local parser", tone: "neutral", icon: Cpu, hint: "Fields read by the rule-based parser, without AI" },
  fixture: { label: "Test fixture", tone: "neutral", icon: FlaskConical, hint: "Canned data used by automated tests" },
}

/** Says truthfully who read the document. Local parsing is never shown as AI. With a
 * model, the badge names it, so a reader can see which model did the work. */
export function SourceBadge({ source, model }: { source: string | null; model?: string | null }) {
  if (!source) return null
  const item = SOURCE[source] ?? { label: source, tone: "neutral" as Tone, icon: Cpu, hint: source }
  const named = model && (source === "gemini" || source === "cache")
  const label = named ? `${source === "cache" ? "Cached " : ""}${modelLabel(model)}` : item.label
  return (
    <Pill tone={item.tone} icon={item.icon}>
      <span title={named ? `${item.hint}: ${model}` : item.hint}>{label}</span>
    </Pill>
  )
}

export function MethodBadge({ method }: { method: string | null }) {
  if (!method) return null
  return method === "ocr" ? (
    <Pill icon={FileScan}>OCR</Pill>
  ) : (
    <Pill icon={FileText}>Text layer</Pill>
  )
}

export function OriginBadge({ source }: { source: "seed" | "upload" }) {
  return source === "seed" ? <Pill>Demo seed</Pill> : <Pill tone="info">Live upload</Pill>
}

const OUTCOME: Record<RuleOutcome, { icon: LucideIcon; className: string; label: string }> = {
  pass: { icon: CheckCircle2, className: "text-success", label: "Passed" },
  info: { icon: CheckCircle2, className: "text-blue", label: "Passed with a note" },
  review: { icon: AlertTriangle, className: "text-warning", label: "Needs review" },
  reject: { icon: XCircle, className: "text-danger", label: "Rejected" },
  skipped: { icon: MinusCircle, className: "text-ink-4", label: "Not applicable" },
}

export function OutcomeIcon({ outcome, className }: { outcome: RuleOutcome; className?: string }) {
  const item = OUTCOME[outcome]
  return <item.icon className={cn("size-4 shrink-0", item.className, className)} aria-label={item.label} />
}

export function outcomeLabel(outcome: RuleOutcome): string {
  return OUTCOME[outcome].label
}

const VENDOR_TONES: Record<string, Tone> = { approved: "success", pending: "warning", blocked: "danger" }
export function VendorStatus({ status }: { status: string }) {
  return (
    <Pill tone={VENDOR_TONES[status] ?? "neutral"} className="capitalize">
      {status}
    </Pill>
  )
}

const PO_TONES: Record<string, Tone> = {
  approved: "success",
  pending_approval: "warning",
  closed: "neutral",
  cancelled: "danger",
}
export function PoStatus({ status, expired }: { status: string; expired?: boolean }) {
  if (expired && status === "approved") return <Pill tone="warning">Expired</Pill>
  return (
    <Pill tone={PO_TONES[status] ?? "neutral"} className="capitalize">
      {status.replace("_", " ")}
    </Pill>
  )
}
