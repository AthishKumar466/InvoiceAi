import { Check, ChevronsUpDown, Database, FileSpreadsheet, Settings2 } from "lucide-react"
import { useNavigate } from "react-router-dom"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useDataset } from "@/hooks/useDataset"
import { cn } from "@/lib/utils"

/** Which company's procurement data the app is working in. Always visible in the header. */
export function DatasetSwitcher({ className }: { className?: string }) {
  const { datasets, current, select, openUpload } = useDataset()
  const navigate = useNavigate()

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className={cn(
          "flex h-8 max-w-[320px] min-w-0 items-center gap-1.5 rounded-md border border-line bg-surface px-2 text-left text-sm shadow-xs transition-colors hover:bg-sunken/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
          className,
        )}
        aria-label={current ? `Procurement data: ${current.name}. Change` : "Choose procurement data"}
      >
        <Database className="size-3.5 shrink-0 text-blue" aria-hidden />
        <span className="hidden shrink-0 text-xs whitespace-nowrap text-ink-4 xl:inline">Checking against</span>
        <span className="truncate font-medium text-ink">{current?.name ?? "Loading"}</span>
        <ChevronsUpDown className="ml-auto size-3.5 shrink-0 text-ink-4" aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-[300px]">
        <DropdownMenuLabel className="text-xs font-normal text-ink-3">
          Invoices are checked against one company&apos;s vendors and purchase orders
        </DropdownMenuLabel>
        {datasets?.map((dataset) => (
          <DropdownMenuItem key={dataset.id} onSelect={() => select(dataset.id)} className="items-start gap-2 py-1.5">
            <Check
              className={cn("mt-0.5 size-3.5 shrink-0", dataset.id === current?.id ? "text-blue" : "text-transparent")}
              aria-hidden
            />
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-1.5">
                <span className="truncate font-medium text-ink">{dataset.name}</span>
                {dataset.source === "demo" && (
                  <span className="rounded-sm bg-sunken px-1 text-2xs font-medium text-ink-3">Demo</span>
                )}
              </span>
              <span className="tnum block text-xs text-ink-3">
                {dataset.vendors} vendors · {dataset.purchase_orders} POs · {dataset.invoices} invoices
              </span>
            </span>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={openUpload} className="gap-2">
          <FileSpreadsheet className="size-3.5" aria-hidden />
          New dataset from a spreadsheet
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => navigate("/import")} className="gap-2">
          <Settings2 className="size-3.5" aria-hidden />
          Manage procurement data
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
