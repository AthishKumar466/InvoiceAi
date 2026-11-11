import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { api } from "@/lib/api"
import type { Activity, RunEvent, RunState, StageState } from "@/lib/types"

const FINISHED = new Set(["completed", "failed", "interrupted"])
// Events can arrive faster than anyone can read them, because many stages take
// milliseconds. Real events are shown in their real order with their real server times,
// but no more often than this. Nothing is invented and nothing is reordered.
const REVEAL_GAP_MS = 170

export function applyEvent(stages: StageState[], event: RunEvent): StageState[] {
  return stages.map((stage) => {
    if (stage.key !== event.stage) return stage
    if (event.status === "progress") {
      // A step inside the stage, such as a model being asked. The stage itself is unchanged.
      const step = { message: event.message, data: event.data as Activity["data"], at: event.created_at }
      return { ...stage, activity: [...stage.activity, step] }
    }
    if (event.status === "running") {
      return { ...stage, status: "running", message: event.message, started_at: event.created_at }
    }
    return {
      ...stage,
      status: event.status,
      message: event.message,
      finished_at: event.created_at,
      duration_ms: event.duration_ms,
      data: event.data,
    }
  })
}

export function applyToRun(run: RunState, event: RunEvent): RunState {
  return { ...run, stages: applyEvent(run.stages, event), events: [...run.events, event] }
}

function blank(stages: StageState[]): StageState[] {
  return stages.map((stage) =>
    stage.status === "not_rerun"
      ? stage
      : {
          ...stage,
          status: "waiting",
          started_at: null,
          finished_at: null,
          duration_ms: null,
          message: null,
          data: null,
          activity: [],
        },
  )
}

export interface LiveRun {
  run: RunState | null
  error: string | null
  live: boolean
}

/**
 * Follows a processing run.
 *
 * State always comes from the server, so a refresh rebuilds the true position from
 * stored events. replay=true shows a just-started run from its first event; otherwise
 * the stream resumes after whatever has already been loaded. If the stream fails, for
 * example behind a proxy that buffers responses, this falls back to polling.
 */
export function useRunStream(runId: string, replay: boolean, reducedMotion: boolean): LiveRun {
  const queryClient = useQueryClient()
  const [run, setRun] = useState<RunState | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [live, setLive] = useState(false)
  const replayRef = useRef(replay)

  useEffect(() => {
    let cancelled = false
    let source: EventSource | null = null
    let poller: ReturnType<typeof setInterval> | null = null
    let revealer: ReturnType<typeof setTimeout> | null = null
    let streamDone = false
    const queue: RunEvent[] = []

    const refreshCaches = () => {
      for (const key of ["invoices", "invoice", "overview", "analytics", "exceptions", "exception-count", "audit", "purchase-orders", "purchase-order", "active-runs"]) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
    }

    const finish = async () => {
      try {
        const final = await api.run(runId)
        if (!cancelled) setRun(final)
      } finally {
        if (!cancelled) setLive(false)
        refreshCaches()
      }
    }

    const reveal = () => {
      revealer = null
      if (cancelled) return
      const next = queue.shift()
      if (next) {
        setRun((current) => (current ? applyToRun(current, next) : current))
        revealer = setTimeout(reveal, reducedMotion ? 0 : REVEAL_GAP_MS)
      } else if (streamDone) {
        void finish()
      }
    }

    const enqueue = (event: RunEvent) => {
      queue.push(event)
      if (revealer === null) reveal()
    }

    const poll = () => {
      if (poller !== null) return
      setLive(true)
      poller = setInterval(async () => {
        try {
          const state = await api.run(runId)
          if (cancelled) return
          setRun(state)
          if (FINISHED.has(state.status)) {
            if (poller !== null) clearInterval(poller)
            setLive(false)
            refreshCaches()
          }
        } catch {
          // A later tick will try again.
        }
      }, 1000)
    }

    const start = async () => {
      let state: RunState
      try {
        state = await api.run(runId)
      } catch (failure) {
        if (!cancelled) setError(failure instanceof Error ? failure.message : "This run could not be loaded.")
        return
      }
      if (cancelled) return

      const shouldReplay = replayRef.current
      if (!shouldReplay && FINISHED.has(state.status)) {
        setRun(state)
        return
      }
      setRun(shouldReplay ? { ...state, status: "running", stages: blank(state.stages), events: [] } : state)
      setLive(true)

      const after = shouldReplay ? 0 : state.last_seq
      source = new EventSource(`/api/runs/${runId}/events?after=${after}`)
      source.addEventListener("stage", (message) => enqueue(JSON.parse((message as MessageEvent).data) as RunEvent))
      source.addEventListener("done", () => {
        source?.close()
        streamDone = true
        if (revealer === null) void finish()
      })
      source.onerror = () => {
        if (streamDone) return
        source?.close()
        poll()
      }
    }

    void start()
    return () => {
      cancelled = true
      source?.close()
      if (poller !== null) clearInterval(poller)
      if (revealer !== null) clearTimeout(revealer)
    }
  }, [runId, queryClient, reducedMotion])

  return { run, error, live }
}
