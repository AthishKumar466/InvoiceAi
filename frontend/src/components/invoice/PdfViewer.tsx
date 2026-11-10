import { ChevronLeft, ChevronRight, Download, FileWarning, Minus, Plus, RotateCcw } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { EmptyState } from "@/components/shared/primitives"
import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

export interface Highlight {
  page: number
  bbox: number[]
  key: string
}

const ZOOMS = [0.75, 1, 1.25, 1.5, 2]

/**
 * Pages are rendered by the server, so a highlight, which is a fraction of the page,
 * always lands exactly where extraction found the value.
 */
export function PdfViewer({
  invoiceId,
  pageCount,
  highlight,
}: {
  invoiceId: string
  pageCount: number
  highlight: Highlight | null
}) {
  const [page, setPage] = useState(1)
  const [zoom, setZoom] = useState(1)
  const [loaded, setLoaded] = useState(false)
  const [broken, setBroken] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const mark = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (highlight && highlight.page !== page) setPage(highlight.page)
  }, [highlight, page])

  useEffect(() => {
    const container = box.current
    if (!highlight || !mark.current || !container) return
    // Scroll this panel only. scrollIntoView would also move the page behind it.
    const outer = container.getBoundingClientRect()
    const inner = mark.current.getBoundingClientRect()
    container.scrollTo({
      top: container.scrollTop + inner.top - outer.top - outer.height / 2 + inner.height / 2,
      left: container.scrollLeft + inner.left - outer.left - outer.width / 2 + inner.width / 2,
      behavior: "smooth",
    })
  }, [highlight?.key, highlight])

  useEffect(() => {
    setLoaded(false)
    setBroken(false)
  }, [page, invoiceId])

  const dpi = zoom > 1.25 ? 216 : 144
  const zoomIndex = ZOOMS.indexOf(zoom)
  const showing = highlight && highlight.page === page ? highlight : null

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-xs">
      <div className="flex h-10 shrink-0 items-center gap-1 border-b px-2">
        <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}>
          <ChevronLeft />
        </Button>
        <span className="tnum text-xs text-ink-3">
          Page {page} of {pageCount}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Next page"
          disabled={page >= pageCount}
          onClick={() => setPage(page + 1)}
        >
          <ChevronRight />
        </Button>
        <div className="ml-auto flex items-center gap-0.5">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Zoom out"
            disabled={zoomIndex <= 0}
            onClick={() => setZoom(ZOOMS[zoomIndex - 1])}
          >
            <Minus />
          </Button>
          <span className="tnum w-9 text-center text-xs text-ink-3">{Math.round(zoom * 100)}%</span>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Zoom in"
            disabled={zoomIndex >= ZOOMS.length - 1}
            onClick={() => setZoom(ZOOMS[zoomIndex + 1])}
          >
            <Plus />
          </Button>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Reset zoom" onClick={() => setZoom(1)}>
                <RotateCcw />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Reset zoom</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Open the original PDF" asChild>
                <a href={`/api/invoices/${invoiceId}/file`} target="_blank" rel="noreferrer">
                  <Download />
                </a>
              </Button>
            </TooltipTrigger>
            <TooltipContent>Open the original PDF</TooltipContent>
          </Tooltip>
        </div>
      </div>
      <div ref={box} className="scroll-thin min-h-0 flex-1 overflow-auto bg-sunken p-3">
        <div className="relative mx-auto" style={{ width: `${zoom * 100}%`, minWidth: 240 }}>
          {!loaded && !broken && <div className="skeleton absolute inset-0 min-h-[420px] rounded-sm" aria-hidden />}
          {broken ? (
            <EmptyState
              icon={FileWarning}
              title="Preview unavailable"
              description="This file could not be displayed."
              className="rounded-sm bg-surface"
            />
          ) : (
            <img
              key={`${page}-${dpi}`}
              src={`/api/invoices/${invoiceId}/pages/${page}?dpi=${dpi}`}
              alt={`Page ${page} of the invoice`}
              onLoad={() => setLoaded(true)}
              onError={() => setBroken(true)}
              className={cn(
                "block w-full rounded-sm bg-white shadow-sm ring-1 ring-line transition-opacity duration-200",
                loaded ? "opacity-100" : "opacity-0",
              )}
            />
          )}
          {showing && (
            <div
              ref={mark}
              key={showing.key}
              className="animate-flash pointer-events-none absolute rounded-[3px] bg-blue/15 ring-2 ring-blue"
              style={{
                left: `${showing.bbox[0] * 100 - 0.4}%`,
                top: `${showing.bbox[1] * 100 - 0.25}%`,
                width: `${(showing.bbox[2] - showing.bbox[0]) * 100 + 0.8}%`,
                height: `${(showing.bbox[3] - showing.bbox[1]) * 100 + 0.5}%`,
              }}
            />
          )}
        </div>
      </div>
    </div>
  )
}
