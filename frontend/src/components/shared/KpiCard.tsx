import { animate, motion, useReducedMotion } from "motion/react"
import { useEffect, useRef, useState } from "react"
import { cn } from "@/lib/utils"

/** Counts up to the real value on first render, and to any new value after that. */
export function CountUp({ value, format }: { value: number; format?: (value: number) => string }) {
  const reduced = useReducedMotion()
  const [shown, setShown] = useState(reduced ? value : 0)
  const previous = useRef(reduced ? value : 0)

  useEffect(() => {
    if (reduced) {
      setShown(value)
      return
    }
    const controls = animate(previous.current, value, {
      duration: 0.7,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: setShown,
    })
    previous.current = value
    return () => controls.stop()
  }, [value, reduced])

  return <>{format ? format(shown) : Math.round(shown).toLocaleString("en-IN")}</>
}

export function KpiCard({
  label,
  value,
  detail,
  index = 0,
  tone,
}: {
  label: string
  value: React.ReactNode
  detail?: React.ReactNode
  index?: number
  tone?: "success" | "warning" | "danger"
}) {
  const accent = tone && { success: "bg-success", warning: "bg-warning", danger: "bg-danger" }[tone]
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.04, ease: [0.22, 1, 0.36, 1] }}
      className="min-w-0 rounded-lg border border-line bg-surface px-4 py-3 shadow-xs"
    >
      <div className="flex items-center gap-1.5 text-xs font-medium text-ink-3">
        {accent && <span className={cn("size-1.5 rounded-full", accent)} aria-hidden />}
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-1 truncate text-3xl font-semibold tracking-tight text-ink">{value}</div>
      <div className="mt-0.5 min-h-4 truncate text-xs text-ink-3">{detail}</div>
    </motion.div>
  )
}
