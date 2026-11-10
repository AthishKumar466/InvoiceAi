import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { api, ApiError } from "@/lib/api"
import type { SessionState } from "@/lib/types"

interface ReviewerContext {
  session: SessionState | undefined
  /** Resolves true once a named reviewer exists, asking for a name if necessary. */
  ensureReviewer: () => Promise<boolean>
}

const Context = createContext<ReviewerContext | null>(null)

export function useSession() {
  return useQuery({ queryKey: ["session"], queryFn: api.session, staleTime: 60_000 })
}

export function ReviewerProvider({ children }: { children: React.ReactNode }) {
  const { data: session } = useSession()
  const queryClient = useQueryClient()
  const [asking, setAsking] = useState(false)
  const [name, setName] = useState("")
  const [error, setError] = useState<string | null>(null)
  const pending = useRef<((value: boolean) => void) | null>(null)

  const ensureReviewer = useCallback(() => {
    if (session?.name) return Promise.resolve(true)
    setAsking(true)
    return new Promise<boolean>((resolve) => {
      pending.current = resolve
    })
  }, [session?.name])

  const close = (result: boolean) => {
    setAsking(false)
    setError(null)
    pending.current?.(result)
    pending.current = null
  }

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    try {
      await api.signIn(name.trim())
      await queryClient.invalidateQueries({ queryKey: ["session"] })
      close(true)
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "That did not work. Please try again.")
    }
  }

  const value = useMemo(() => ({ session, ensureReviewer }), [session, ensureReviewer])

  return (
    <Context.Provider value={value}>
      {children}
      <Dialog open={asking} onOpenChange={(open) => !open && close(false)}>
        <DialogContent className="sm:max-w-sm">
          <form onSubmit={submit} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>Who is reviewing?</DialogTitle>
              <DialogDescription>Your name is recorded against every change in the audit trail.</DialogDescription>
            </DialogHeader>
            <div className="grid gap-1.5">
              <Label htmlFor="reviewer-name">Your name</Label>
              <Input
                id="reviewer-name"
                autoFocus
                value={name}
                maxLength={80}
                onChange={(event) => setName(event.target.value)}
                aria-invalid={!!error}
              />
              {error && <p className="text-xs text-danger-ink">{error}</p>}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => close(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={!name.trim()}>
                Continue
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Context.Provider>
  )
}

export function useReviewer(): ReviewerContext {
  const value = useContext(Context)
  if (!value) throw new Error("useReviewer must be used inside ReviewerProvider")
  return value
}
