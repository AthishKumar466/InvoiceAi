import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import { DatasetUploadDialog } from "@/components/datasets/DatasetUploadDialog"
import { api, currentDatasetId, setDatasetId } from "@/lib/api"
import type { Dataset } from "@/lib/types"

interface DatasetContext {
  datasets: Dataset[] | undefined
  /** The procurement data this browser checks invoices against. */
  current: Dataset | undefined
  select: (id: number, options?: { quiet?: boolean }) => void
  /** Opens the dialog that turns a spreadsheet into a new dataset. */
  openUpload: () => void
}

const Context = createContext<DatasetContext | null>(null)

// Queries that do not depend on the dataset survive a switch; everything else reloads.
const GLOBAL_KEYS = new Set(["datasets", "session", "settings", "samples", "audit", "audit-verify"])

export function DatasetProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient()
  const { data } = useQuery({ queryKey: ["datasets"], queryFn: api.datasets, staleTime: 30_000 })
  const [selected, setSelected] = useState<number | null>(currentDatasetId())
  const [uploading, setUploading] = useState(false)
  const datasets = data?.items
  // The server lists the demo company first, and falls back to it for an unknown id.
  const current = datasets?.find((item) => item.id === selected) ?? datasets?.[0]

  useEffect(() => {
    if (current && current.id !== selected) {
      setDatasetId(current.id)
      setSelected(current.id)
    }
  }, [current, selected])

  const select = useCallback(
    (id: number, options?: { quiet?: boolean }) => {
      if (id === currentDatasetId()) return
      setDatasetId(id)
      setSelected(id)
      void queryClient.resetQueries({ predicate: (query) => !GLOBAL_KEYS.has(String(query.queryKey[0])) })
      const name = datasets?.find((item) => item.id === id)?.name
      if (name && !options?.quiet) toast.success(`Now checking against ${name}`)
    },
    [datasets, queryClient],
  )

  const openUpload = useCallback(() => setUploading(true), [])

  const value = useMemo(() => ({ datasets, current, select, openUpload }), [datasets, current, select, openUpload])

  return (
    <Context.Provider value={value}>
      {children}
      <DatasetUploadDialog
        open={uploading}
        onOpenChange={setUploading}
        onCreated={async (dataset) => {
          await queryClient.invalidateQueries({ queryKey: ["datasets"] })
          setDatasetId(dataset.id)
          setSelected(dataset.id)
          void queryClient.resetQueries({ predicate: (query) => !GLOBAL_KEYS.has(String(query.queryKey[0])) })
          toast.success(`${dataset.name} is ready`, {
            description: "Invoices you upload now are checked against this data.",
          })
        }}
      />
    </Context.Provider>
  )
}

export function useDataset(): DatasetContext {
  const context = useContext(Context)
  if (!context) throw new Error("useDataset must be used inside DatasetProvider")
  return context
}
