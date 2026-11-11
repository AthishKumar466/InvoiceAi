import { ArrowRight, Database, FileUp, PlayCircle, X } from "lucide-react"
import { AnimatePresence, motion } from "motion/react"
import { useState } from "react"
import { Link } from "react-router-dom"
import { useDataset } from "@/hooks/useDataset"

const KEY = "invoiceai.start-here.dismissed"

function dismissed(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1"
  } catch {
    return false
  }
}

/** A first visit's three ways in. Dismissed once, it stays dismissed in this browser. */
export function StartHere() {
  const { openUpload } = useDataset()
  const [hidden, setHidden] = useState(dismissed)

  const close = () => {
    setHidden(true)
    try {
      window.localStorage.setItem(KEY, "1")
    } catch {
      // Without storage it simply shows again next visit.
    }
  }

  const steps = [
    {
      icon: PlayCircle,
      title: "Run a sample invoice",
      text: "Pick a prepared scenario and watch it go from PDF to decision, live.",
      action: (
        <Link to="/upload" className="inline-flex items-center gap-1 font-medium text-blue hover:underline">
          Open samples
          <ArrowRight className="size-3" aria-hidden />
        </Link>
      ),
    },
    {
      icon: FileUp,
      title: "Upload your own PDF",
      text: "Any invoice PDF, text or scanned. Use synthetic documents only.",
      action: (
        <Link to="/upload" className="inline-flex items-center gap-1 font-medium text-blue hover:underline">
          Upload a PDF
          <ArrowRight className="size-3" aria-hidden />
        </Link>
      ),
    },
    {
      icon: Database,
      title: "Check against your data",
      text: "Upload a company's vendors and POs as one spreadsheet, and the same invoice may be decided differently.",
      action: (
        <button type="button" onClick={openUpload} className="inline-flex items-center gap-1 font-medium text-blue hover:underline">
          Upload a spreadsheet
          <ArrowRight className="size-3" aria-hidden />
        </button>
      ),
    },
  ]

  return (
    <AnimatePresence initial={false}>
      {!hidden && (
        <motion.section
          aria-label="Start here"
          initial={{ opacity: 0, y: -4 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, height: 0, marginBottom: 0 }}
          className="relative mb-3 overflow-hidden rounded-lg border border-blue-line bg-blue-soft/50"
        >
          <button
            type="button"
            onClick={close}
            aria-label="Dismiss the start guide"
            className="absolute top-2.5 right-2.5 rounded-sm p-1 text-ink-3 transition-colors hover:bg-surface hover:text-ink"
          >
            <X className="size-3.5" />
          </button>
          <div className="px-4 pt-3.5 pr-10">
            <h2 className="text-sm font-semibold text-ink">Start here</h2>
            <p className="text-xs text-ink-3">
              InvoiceAI reads an invoice with AI, then decides with plain business rules. Three ways to see it work:
            </p>
          </div>
          <ol className="grid grid-cols-1 gap-2 p-3 sm:grid-cols-3">
            {steps.map((step, index) => (
              <li key={step.title} className="flex gap-2.5 rounded-md border border-line bg-surface p-3">
                <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-blue-soft text-blue">
                  <step.icon className="size-3.5" aria-hidden />
                </span>
                <span className="min-w-0 text-xs">
                  <span className="block text-sm font-medium text-ink">
                    <span className="text-ink-4">{index + 1}.</span> {step.title}
                  </span>
                  <span className="mt-0.5 block text-ink-3">{step.text}</span>
                  <span className="mt-1.5 block">{step.action}</span>
                </span>
              </li>
            ))}
          </ol>
        </motion.section>
      )}
    </AnimatePresence>
  )
}
