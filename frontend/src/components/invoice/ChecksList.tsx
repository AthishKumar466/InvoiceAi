import { ChevronDown } from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useState } from "react"
import { Card, CardHeader } from "@/components/shared/primitives"
import { OutcomeIcon, outcomeLabel } from "@/components/shared/status"
import type { ValidationRule } from "@/lib/types"
import { cn } from "@/lib/utils"

const STAGE_LABELS: Record<string, string> = {
  field_extraction: "Extraction",
  vendor_verification: "Vendor verification",
  po_matching: "Purchase order matching",
  duplicate_detection: "Duplicate detection",
  financial_validation: "Financial validation",
}

function humanise(key: string): string {
  const text = key.replace(/_/g, " ")
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function Value({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <span className="text-ink-4">—</span>
  if (typeof value === "boolean") return <>{value ? "Yes" : "No"}</>
  if (typeof value === "string" || typeof value === "number") return <>{String(value)}</>
  return <code className="text-2xs break-all">{JSON.stringify(value)}</code>
}

function Calculation({ data }: { data: Record<string, unknown> }) {
  const rows = (data.lines as Record<string, unknown>[] | undefined) ?? null
  const scalars = Object.entries(data).filter(([key, value]) => key !== "lines" && typeof value !== "object")
  return (
    <div className="space-y-2">
      {scalars.length > 0 && (
        <dl className="grid grid-cols-1 gap-x-6 gap-y-0.5 sm:grid-cols-2">
          {scalars.map(([key, value]) => (
            <div key={key} className="flex justify-between gap-3 text-xs">
              <dt className="text-ink-3">{humanise(key)}</dt>
              <dd className="tnum font-medium text-ink">
                <Value value={value} />
              </dd>
            </div>
          ))}
        </dl>
      )}
      {rows && rows.length > 0 && (
        <div className="scroll-thin overflow-x-auto">
          <table className="tnum w-full text-xs">
            <thead>
              <tr className="text-left text-ink-3">
                {Object.keys(rows[0]).map((key) => (
                  <th key={key} className="pr-3 pb-0.5 font-medium whitespace-nowrap">
                    {humanise(key)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>
                  {Object.values(row).map((cell, column) => (
                    <td key={column} className="max-w-[220px] truncate pr-3 text-ink-2">
                      <Value value={cell} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function Rule({ rule }: { rule: ValidationRule }) {
  const hasDetail = !!rule.calculation && Object.keys(rule.calculation).length > 0
  const flagged = rule.outcome === "review" || rule.outcome === "reject"
  const [open, setOpen] = useState(flagged && hasDetail)
  return (
    <li className={cn("px-4 py-2", rule.outcome === "skipped" && "opacity-60")}>
      <button
        type="button"
        disabled={!hasDetail}
        onClick={() => setOpen((value) => !value)}
        aria-expanded={hasDetail ? open : undefined}
        className="flex w-full items-start gap-2.5 text-left"
      >
        <OutcomeIcon outcome={rule.outcome} className="mt-0.5" />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className="text-sm font-medium text-ink">{rule.name}</span>
            <span className="font-mono text-2xs text-ink-4">{rule.code}</span>
            <span className="sr-only">{outcomeLabel(rule.outcome)}</span>
          </span>
          <span className="block text-sm text-ink-2">{rule.message}</span>
        </span>
        {hasDetail && (
          <ChevronDown
            className={cn("mt-1 size-3.5 shrink-0 text-ink-4 transition-transform duration-200", open && "rotate-180")}
            aria-hidden
          />
        )}
      </button>
      <AnimatePresence initial={false}>
        {open && hasDetail && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.2 }}
            className="overflow-hidden"
          >
            <div className="mt-2 ml-6.5 rounded-md bg-surface-muted p-2.5">
              <Calculation data={rule.calculation!} />
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </li>
  )
}

export function ChecksList({ rules }: { rules: ValidationRule[] }) {
  const groups = Object.keys(STAGE_LABELS)
    .map((stage) => ({ stage, rules: rules.filter((rule) => rule.stage === stage) }))
    .filter((group) => group.rules.length > 0)
  return (
    <div className="space-y-3">
      {groups.map((group) => {
        const executed = group.rules.filter((rule) => rule.outcome !== "skipped")
        const flagged = executed.filter((rule) => rule.outcome === "review" || rule.outcome === "reject").length
        return (
          <Card key={group.stage}>
            <CardHeader
              title={STAGE_LABELS[group.stage]}
              subtitle={flagged ? `${flagged} of ${executed.length} flagged` : `${executed.length} passed`}
            />
            <ul className="divide-y divide-line border-t">
              {group.rules.map((rule) => (
                <Rule key={rule.code} rule={rule} />
              ))}
            </ul>
          </Card>
        )
      })}
    </div>
  )
}
