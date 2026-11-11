import { describe, expect, it } from "vitest"
import type { RunEvent, StageState } from "@/lib/types"
import { applyEvent } from "./useRunStream"

const stage = (key: string): StageState => ({
  key,
  label: key,
  status: "waiting",
  started_at: null,
  finished_at: null,
  duration_ms: null,
  message: null,
  data: null,
  activity: [],
})

const event = (over: Partial<RunEvent>): RunEvent => ({
  seq: 1,
  stage: "ocr",
  status: "running",
  message: "",
  data: null,
  duration_ms: null,
  created_at: "2026-11-06T10:00:00.000Z",
  ...over,
})

describe("applyEvent", () => {
  it("moves one stage forward and leaves the others waiting", () => {
    const next = applyEvent([stage("file_validation"), stage("ocr")], event({ message: "Checking" }))
    expect(next[0].status).toBe("waiting")
    expect(next[1]).toMatchObject({ status: "running", message: "Checking", started_at: "2026-11-06T10:00:00.000Z" })
  })

  it("keeps the server's own duration and timestamp, never a client estimate", () => {
    const started = applyEvent([stage("ocr")], event({}))
    const finished = applyEvent(
      started,
      event({ status: "completed", duration_ms: 1290, created_at: "2026-11-06T10:00:01.290Z", data: { result: "pass" } }),
    )
    expect(finished[0]).toMatchObject({
      status: "completed",
      duration_ms: 1290,
      started_at: "2026-11-06T10:00:00.000Z",
      finished_at: "2026-11-06T10:00:01.290Z",
    })
  })

  it("records a failed stage", () => {
    const next = applyEvent([stage("ocr")], event({ status: "failed", message: "Tesseract is not installed" }))
    expect(next[0]).toMatchObject({ status: "failed", message: "Tesseract is not installed" })
  })

  it("adds a progress step to a running stage without changing its status", () => {
    const running = applyEvent([stage("field_extraction")], event({ stage: "field_extraction" }))
    const asked = applyEvent(
      running,
      event({
        stage: "field_extraction",
        status: "progress",
        message: "Sending the document text to gemini-3.6-flash.",
        data: { kind: "attempt", model: "gemini-3.6-flash", role: "main" },
      }),
    )
    expect(asked[0].status).toBe("running")
    expect(asked[0].activity).toHaveLength(1)
    expect(asked[0].activity[0]).toMatchObject({ message: "Sending the document text to gemini-3.6-flash." })
    expect(asked[0].activity[0].data).toMatchObject({ kind: "attempt", model: "gemini-3.6-flash" })
  })

  it("ignores an event for an unknown stage", () => {
    const stages = [stage("ocr")]
    expect(applyEvent(stages, event({ stage: "other" }))).toEqual(stages)
  })
})
