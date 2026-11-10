import { describe, expect, it } from "vitest"
import { clock, dateShort, duration, fileSize, money, moneyCompact, quantity, withoutOutcome } from "./format"

describe("money", () => {
  it("uses Indian grouping for rupees", () => {
    expect(money("161070.00", "INR")).toBe("₹1,61,070.00")
  })
  it("formats other currencies in a consistent order", () => {
    expect(money("20700.00", "USD")).toBe("$20,700.00")
    expect(money("12990.00", "EUR")).toBe("€12,990.00")
  })
  it("shows a dash for a missing amount instead of zero", () => {
    expect(money(null, "INR")).toBe("—")
    expect(money("", "INR")).toBe("—")
  })
  it("keeps exact paise", () => {
    expect(money("0.10", "INR")).toBe("₹0.10")
  })
})

describe("moneyCompact", () => {
  it("uses lakh and crore for rupees", () => {
    expect(moneyCompact("7552000", "INR")).toBe("₹75.52 L")
    expect(moneyCompact("12500000", "INR")).toBe("₹1.25 Cr")
  })
  it("uses K and M elsewhere", () => {
    expect(moneyCompact("59500", "USD")).toBe("$59.5K")
    expect(moneyCompact("2500000", "EUR")).toBe("€2.50M")
  })
})

describe("durations and sizes", () => {
  it("reads naturally at each scale", () => {
    expect(duration(0)).toBe("<1 ms")
    expect(duration(14)).toBe("14 ms")
    expect(duration(1290)).toBe("1.29 s")
    expect(duration(null)).toBe("—")
    expect(fileSize(2843)).toBe("2.8 KB")
  })
})

describe("dates and quantities", () => {
  it("shows a plain date without shifting the day", () => {
    expect(dateShort("2026-10-28")).toBe("28 Oct 2026")
  })
  it("gives stage times to the millisecond", () => {
    expect(clock("2026-10-28T10:00:00.007Z")).toMatch(/\.007$/)
  })
  it("drops needless decimals from quantities", () => {
    expect(quantity("200")).toBe("200")
    expect(quantity("2.5")).toBe("2.5")
  })
})

describe("withoutOutcome", () => {
  it("removes an outcome the heading already states", () => {
    expect(withoutOutcome("Approved for payment processing. Invoice X matches.")).toBe("Invoice X matches.")
    expect(withoutOutcome("Needs review. Line 2 is wrong.")).toBe("Line 2 is wrong.")
    expect(withoutOutcome("Rejected. Duplicate.")).toBe("Duplicate.")
  })
  it("leaves anything else alone", () => {
    expect(withoutOutcome("All checks pass.")).toBe("All checks pass.")
  })
})
