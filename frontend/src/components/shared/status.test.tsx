import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { MethodBadge, OriginBadge, SourceBadge, StatusBadge } from "./status"

describe("StatusBadge", () => {
  it("always pairs colour with a word", () => {
    render(
      <>
        <StatusBadge status="APPROVED" />
        <StatusBadge status="NEEDS_REVIEW" />
        <StatusBadge status="REJECTED" />
      </>,
    )
    expect(screen.getByText("Approved")).toBeInTheDocument()
    expect(screen.getByText("Needs review")).toBeInTheDocument()
    expect(screen.getByText("Rejected")).toBeInTheDocument()
  })
})

describe("SourceBadge", () => {
  it("never presents local parsing as AI", () => {
    render(<SourceBadge source="local" />)
    expect(screen.getByText("Local parser")).toBeInTheDocument()
    expect(screen.queryByText(/gemini|ai/i)).not.toBeInTheDocument()
  })
  it("distinguishes a live result, a cached one and a fixture", () => {
    render(
      <>
        <SourceBadge source="gemini" />
        <SourceBadge source="cache" />
        <SourceBadge source="fixture" />
      </>,
    )
    expect(screen.getByText("Gemini")).toBeInTheDocument()
    expect(screen.getByText("Cached Gemini")).toBeInTheDocument()
    expect(screen.getByText("Test fixture")).toBeInTheDocument()
  })
  it("renders nothing before extraction has run", () => {
    const { container } = render(<SourceBadge source={null} />)
    expect(container).toBeEmptyDOMElement()
  })
})

describe("other badges", () => {
  it("separates seeded data from live uploads", () => {
    render(
      <>
        <OriginBadge source="seed" />
        <OriginBadge source="upload" />
      </>,
    )
    expect(screen.getByText("Demo seed")).toBeInTheDocument()
    expect(screen.getByText("Live upload")).toBeInTheDocument()
  })
  it("names the reading method", () => {
    render(<MethodBadge method="ocr" />)
    expect(screen.getByText("OCR")).toBeInTheDocument()
  })
})
