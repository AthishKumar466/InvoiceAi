import { useQuery } from "@tanstack/react-query"
import {
  Activity,
  BarChart3,
  Building2,
  ClipboardList,
  FileStack,
  FileUp,
  LayoutDashboard,
  Loader2,
  LogOut,
  Menu,
  Search,
  Settings,
  ShieldAlert,
  ShoppingCart,
  Table2,
  Upload,
} from "lucide-react"
import { motion } from "motion/react"
import { useState } from "react"
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet"
import { DatasetSwitcher } from "@/components/datasets/DatasetSwitcher"
import { useReviewer } from "@/hooks/useReviewer"
import { api } from "@/lib/api"
import { modelLabel } from "@/lib/format"
import { cn } from "@/lib/utils"

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("flex items-center gap-2", className)}>
      <svg viewBox="0 0 32 32" className="size-6 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="8" fill="var(--ink)" />
        <path d="M10 8.5h8.2L22 12.3V23.5H10z" fill="#fff" />
        <path
          d="m13 17.2 2.1 2.1 3.9-4"
          fill="none"
          stroke="var(--accent-blue)"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span className="text-[15px] font-semibold tracking-tight text-ink">InvoiceAI</span>
    </span>
  )
}

const GROUPS = [
  {
    label: "Accounts payable",
    items: [
      { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
      { to: "/inbox", label: "Invoice inbox", icon: FileStack },
      { to: "/upload", label: "Upload", icon: FileUp },
      { to: "/exceptions", label: "Exceptions", icon: ShieldAlert, count: true },
    ],
  },
  {
    label: "Procurement",
    items: [
      { to: "/vendors", label: "Vendors", icon: Building2 },
      { to: "/purchase-orders", label: "Purchase orders", icon: ShoppingCart },
      { to: "/import", label: "Procurement data", icon: Table2 },
    ],
  },
  {
    label: "Insight",
    items: [
      { to: "/analytics", label: "Analytics", icon: BarChart3 },
      { to: "/audit", label: "Audit trail", icon: ClipboardList },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
]

function SidebarContent({ onNavigate, layoutPrefix }: { onNavigate?: () => void; layoutPrefix: string }) {
  const { session } = useReviewer()
  const { data: exceptions } = useQuery({
    queryKey: ["exception-count"],
    queryFn: () => api.exceptions({ status: "open", page_size: 1 }),
    refetchInterval: 30_000,
  })
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 })
  const aiReady = settings?.ai.key_configured

  const signOut = async () => {
    await api.signOut()
    window.location.reload()
  }

  return (
    <div className="flex h-full flex-col">
      <Link to="/" onClick={onNavigate} className="flex h-[52px] shrink-0 items-center px-4">
        <Logo />
      </Link>
      <nav className="scroll-thin flex-1 space-y-4 overflow-y-auto px-2.5 pt-1 pb-3" aria-label="Main">
        {GROUPS.map((group) => (
          <div key={group.label}>
            <p className="px-2 pb-1 text-2xs font-medium text-ink-4">{group.label}</p>
            <ul className="space-y-px">
              {group.items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        "relative flex h-8 items-center gap-2 rounded-md px-2 text-sm transition-colors duration-150",
                        isActive ? "font-medium text-ink" : "text-ink-3 hover:bg-sunken/70 hover:text-ink",
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && (
                          <motion.span
                            layoutId={`${layoutPrefix}-nav-active`}
                            className="absolute inset-0 rounded-md bg-surface shadow-sm ring-1 ring-line"
                            transition={{ type: "spring", stiffness: 520, damping: 40 }}
                          />
                        )}
                        <item.icon
                          className={cn("relative size-4 shrink-0", isActive && "text-blue")}
                          strokeWidth={isActive ? 2.1 : 1.8}
                          aria-hidden
                        />
                        <span className="relative flex-1 truncate">{item.label}</span>
                        {item.count && !!exceptions?.total && (
                          <span className="tnum relative rounded-sm bg-warning-soft px-1 text-2xs font-medium text-warning-ink">
                            {exceptions.total}
                          </span>
                        )}
                      </>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="shrink-0 space-y-2 border-t border-line p-3">
        <div className="space-y-0.5 text-xs text-ink-3">
          <p className="flex items-center gap-1.5">
            <span className={cn("size-1.5 rounded-full", aiReady ? "bg-success" : "bg-ink-4")} aria-hidden />
            {aiReady ? `AI: ${modelLabel(settings?.ai.model)}` : "AI extraction off: local parser"}
          </p>
          {aiReady && settings?.ai.backup_model && (
            <p className="pl-3 text-2xs text-ink-4">Backup: {modelLabel(settings.ai.backup_model)}</p>
          )}
        </div>
        {session?.name && (
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-xs font-medium text-ink-2">{session.name}</span>
            <button
              type="button"
              onClick={signOut}
              aria-label="Sign out"
              className="rounded-sm p-0.5 text-ink-4 transition-colors hover:text-ink"
            >
              <LogOut className="size-3.5" />
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

function ActiveRuns() {
  const { data } = useQuery({
    queryKey: ["active-runs"],
    queryFn: api.activeRuns,
    refetchInterval: (query) => (query.state.data?.runs.length ? 1500 : 10_000),
  })
  const run = data?.runs[0]
  if (!run) return null
  return (
    <Link
      to={`/runs/${run.id}`}
      className="hidden h-8 items-center gap-1.5 rounded-md border border-blue-line bg-blue-soft px-2 text-xs font-medium text-blue-ink transition-colors hover:bg-blue-soft/70 md:flex"
    >
      <Loader2 className="size-3.5 animate-spin" aria-hidden />
      Processing {data.runs.length > 1 ? `${data.runs.length} invoices` : run.file_name}
    </Link>
  )
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [drawer, setDrawer] = useState(false)
  const [search, setSearch] = useState("")
  const navigate = useNavigate()
  const location = useLocation()

  const submitSearch = (event: React.FormEvent) => {
    event.preventDefault()
    navigate(`/inbox?q=${encodeURIComponent(search.trim())}`)
    setSearch("")
  }

  return (
    <div className="min-h-svh lg:pl-[228px]">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[228px] border-r border-line bg-canvas lg:block">
        <SidebarContent layoutPrefix="desktop" />
      </aside>

      <Sheet open={drawer} onOpenChange={setDrawer}>
        <SheetContent side="left" className="w-[260px] gap-0 border-line bg-canvas p-0 sm:max-w-[260px]">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SheetDescription className="sr-only">Main sections of InvoiceAI</SheetDescription>
          <SidebarContent layoutPrefix="drawer" onNavigate={() => setDrawer(false)} />
        </SheetContent>
      </Sheet>

      <header className="sticky top-0 z-20 flex h-[52px] items-center gap-2 border-b border-line bg-canvas px-4 lg:px-6">
        <Button variant="ghost" size="icon-sm" className="lg:hidden" aria-label="Open navigation" onClick={() => setDrawer(true)}>
          <Menu />
        </Button>
        <Link to="/" className="lg:hidden" aria-label="InvoiceAI home">
          <Logo className="[&>span]:hidden sm:[&>span]:inline" />
        </Link>
        <DatasetSwitcher className="ml-auto max-w-[160px] sm:max-w-[240px] lg:ml-0 xl:max-w-[320px]" />
        <form onSubmit={submitSearch} role="search" className="relative hidden w-full max-w-[260px] md:block lg:max-w-[300px]">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-4" aria-hidden />
          <Input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search invoices, vendors, POs"
            aria-label="Search invoices"
            className="h-8 border-line bg-surface pl-8 text-sm shadow-none"
          />
        </form>
        <div className="flex items-center gap-2 lg:ml-auto">
          <ActiveRuns />
          <Button size="sm" asChild>
            <Link to="/upload">
              <Upload />
              <span className="hidden sm:inline">Upload invoice</span>
            </Link>
          </Button>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1440px] px-4 py-5 lg:px-6">
        <motion.div
          key={location.pathname}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
        >
          {children}
        </motion.div>
      </main>
    </div>
  )
}

export function FooterNote() {
  return (
    <p className="mt-6 flex items-center gap-1.5 text-xs text-ink-4">
      <Activity className="size-3" aria-hidden />
      All vendors, purchase orders and invoices here are fictional demonstration data.
    </p>
  )
}
