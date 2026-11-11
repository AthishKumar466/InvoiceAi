import { describe, expect, it } from "vitest"
import type { Activity, StageState } from "@/lib/types"
import { activeReader, focusStage, readers } from "./model"

const ai = { enabled: true, model: "gemini-3.6-flash", backup_model: "gemini-3.5-flash", per_minute_limit: 5 }

function extraction(status: StageState["status"], activity: Activity[], data: StageState["data"] = null): StageState {
  return {
    key: "field_extraction",
    label: "Field extraction",
    status,
    started_at: "2026-11-11T10:00:00.000Z",
    finished_at: null,
    duration_ms: null,
    message: null,
    data,
    activity,
  }
}

const step = (data: Activity["data"], at = "2026-11-11T10:00:00.100Z"): Activity => ({ message: "", data, at })

describe("readers", () => {
  it("shows the main model reading while the backup and local parser stand by", () => {
    const rows = readers(extraction("running", [step({ kind: "attempt", model: "gemini-3.6-flash", role: "main" })]), ai)
    expect(rows.map((row) => [row.name, row.state])).toEqual([
      ["gemini-3.6-flash", "asking"],
      ["gemini-3.5-flash", "standby"],
      ["Local parser", "standby"],
    ])
    expect(activeReader(rows)?.name).toBe("gemini-3.6-flash")
  })

  it("follows a handover to the backup after the main model is overloaded", () => {
    const rows = readers(
      extraction(
        "completed",
        [
          step({ kind: "attempt", model: "gemini-3.6-flash", role: "main" }),
          step({ kind: "attempt_failed", model: "gemini-3.6-flash", error: "server", ms: 812, next: "backup" }),
          step({ kind: "attempt", model: "gemini-3.5-flash", role: "backup" }),
          step({ kind: "attempt_ok", model: "gemini-3.5-flash", ms: 4210 }),
        ],
        { source: "gemini", model: "gemini-3.5-flash" },
      ),
      ai,
    )
    expect(rows.map((row) => [row.state, row.detail, row.ms])).toEqual([
      ["failed", "Overloaded", 812],
      ["answered", null, 4210],
      ["not_needed", null, null],
    ])
    expect(activeReader(rows)?.name).toBe("gemini-3.5-flash")
  })

  it("shows a wait for capacity on the next model to be asked", () => {
    const rows = readers(extraction("running", [step({ kind: "queue", seconds: 23, limit: 5 })]), ai)
    expect(rows[0]).toMatchObject({ state: "waiting", ms: 23_000 })
  })

  it("marks a cached result and the local parser truthfully", () => {
    const cached = readers(extraction("completed", [step({ kind: "cache", model: "gemini-3.6-flash" })], { source: "cache" }), ai)
    expect(cached[0].state).toBe("cached")
    const local = readers(
      extraction("completed", [step({ kind: "local", reason: "missing_key" })], { source: "local" }),
      { ...ai, enabled: false },
    )
    expect(local.map((row) => row.state)).toEqual(["off", "off", "used"])
    expect(local[2].detail).toBe("No API key")
  })
})

describe("focusStage", () => {
  it("prefers the running stage, then a flagged one", () => {
    const base = { activity: [], started_at: null, finished_at: null, duration_ms: null, message: null }
    const run = {
      stages: [
        { ...base, key: "vendor_verification", label: "", status: "completed", data: { result: "pass" } },
        { ...base, key: "financial_validation", label: "", status: "completed", data: { result: "review" } },
        { ...base, key: "decision", label: "", status: "completed", data: { result: "review" } },
      ],
    } as unknown as Parameters<typeof focusStage>[0]
    expect(focusStage(run)).toBe("financial_validation")
  })
})
