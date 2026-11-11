// Display formatting only. Amounts arrive as exact strings and are converted to numbers
// here purely to be printed, never to be calculated with.

const LOCALE: Record<string, string> = { INR: "en-IN", USD: "en-US", EUR: "en-IE" }

export function money(amount: string | number | null | undefined, currency?: string | null): string {
  if (amount === null || amount === undefined || amount === "") return "—"
  const value = Number(amount)
  if (!currency) return value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  try {
    return new Intl.NumberFormat(LOCALE[currency] ?? "en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value)
  } catch {
    return `${currency} ${value.toFixed(2)}`
  }
}

/** Short form for headline figures: lakh and crore for rupees, K and M elsewhere. */
export function moneyCompact(amount: string | number, currency: string): string {
  const value = Number(amount)
  if (currency === "INR") {
    if (Math.abs(value) >= 1e7) return `₹${(value / 1e7).toFixed(2)} Cr`
    if (Math.abs(value) >= 1e5) return `₹${(value / 1e5).toFixed(2)} L`
    return `₹${Math.round(value).toLocaleString("en-IN")}`
  }
  const symbol = currency === "USD" ? "$" : currency === "EUR" ? "€" : `${currency} `
  if (Math.abs(value) >= 1e6) return `${symbol}${(value / 1e6).toFixed(2)}M`
  if (Math.abs(value) >= 1e3) return `${symbol}${(value / 1e3).toFixed(1)}K`
  return `${symbol}${Math.round(value)}`
}

export function quantity(value: string | null | undefined): string {
  if (value === null || value === undefined) return "—"
  return Number(value).toLocaleString("en-IN", { maximumFractionDigits: 4 })
}

export function dateShort(value: string | null | undefined): string {
  if (!value) return "—"
  const parsed = value.length === 10 ? new Date(`${value}T00:00:00`) : new Date(value)
  return parsed.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" })
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—"
  return new Date(value).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
}

/** Time of day with milliseconds, for stage timestamps. */
export function clock(value: string | null | undefined): string {
  if (!value) return ""
  const parsed = new Date(value)
  const time = parsed.toLocaleTimeString("en-GB", { hour12: false })
  return `${time}.${String(parsed.getMilliseconds()).padStart(3, "0")}`
}

export function duration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—"
  if (ms < 1) return "<1 ms"
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(2)} s`
}

export function monthLabel(value: string): string {
  const [year, month] = value.split("-").map(Number)
  return new Date(year, month - 1, 1).toLocaleDateString("en-GB", { month: "short" })
}

export function monthYear(value: string): string {
  const [year, month] = value.split("-").map(Number)
  return new Date(year, month - 1, 1).toLocaleDateString("en-GB", { month: "short", year: "numeric" })
}

export function relative(value: string | null | undefined): string {
  if (!value) return "—"
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000)
  if (seconds < 45) return "just now"
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} hr ago`
  const days = Math.round(hours / 24)
  if (days < 30) return `${days} day${days === 1 ? "" : "s"} ago`
  return dateShort(value)
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function shortHash(value: string): string {
  return `${value.slice(0, 10)}…${value.slice(-6)}`
}

/** Summaries open with the outcome. Where a heading already says it, this drops it. */
export function withoutOutcome(summary: string | null | undefined): string {
  return (summary ?? "").replace(/^(Approved for payment processing\.|Needs review\.|Rejected\.)\s*/, "")
}

/** "gemini-3.6-flash" becomes "Gemini 3.6 Flash". Unknown names are returned as they are. */
export function modelLabel(model: string | null | undefined): string {
  if (!model) return ""
  const match = /^gemini-([\d.]+)-(.+)$/.exec(model)
  if (!match) return model
  const variant = match[2]
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
  return `Gemini ${match[1]} ${variant}`
}
