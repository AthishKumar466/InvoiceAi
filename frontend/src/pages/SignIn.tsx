import { useQueryClient } from "@tanstack/react-query"
import { motion } from "motion/react"
import { useState } from "react"
import { Logo } from "@/components/layout/AppShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { api, ApiError } from "@/lib/api"

export default function SignInPage() {
  const [name, setName] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const queryClient = useQueryClient()

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.signIn(name.trim(), password)
      await queryClient.invalidateQueries()
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "That did not work. Please try again.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-svh items-center justify-center bg-canvas px-4">
      <motion.form
        onSubmit={submit}
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
        className="w-full max-w-[340px] rounded-xl border border-line bg-surface p-6 shadow-md"
      >
        <Logo />
        <h1 className="mt-5 text-xl font-semibold">Sign in to the demo</h1>
        <p className="mt-0.5 text-sm text-ink-3">Intelligent accounts payable automation.</p>
        <div className="mt-5 grid gap-3.5">
          <div className="grid gap-1.5">
            <Label htmlFor="name">Your name</Label>
            <Input id="name" autoFocus required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="password">Access password</Label>
            <Input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-invalid={!!error}
            />
          </div>
          {error && <p className="text-xs text-danger-ink">{error}</p>}
          <Button type="submit" disabled={busy || !name.trim()}>
            {busy ? "Signing in" : "Sign in"}
          </Button>
        </div>
      </motion.form>
    </div>
  )
}
