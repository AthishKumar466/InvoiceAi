import path from "node:path"
import { expect, test, type Page } from "@playwright/test"

const DEMO = path.resolve(import.meta.dirname, "../../sample_data/invoices/demo")
const CLIENT_WORKBOOK = path.resolve(import.meta.dirname, "../../sample_data/procurement/sample_client_procurement.xlsx")
const SHOTS = path.resolve(import.meta.dirname, "../test-results/screens")

// Tests share one database and build on each other, like a real session would.
test.describe.configure({ mode: "serial" })

let problems: string[] = []

test.beforeEach(async ({ page }) => {
  problems = []
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(`console: ${message.text()}`)
  })
  page.on("pageerror", (error) => problems.push(`page: ${error.message}`))
})

test.afterEach(() => {
  // Rejected requests that a test provokes on purpose are logged by the browser.
  const real = problems.filter((item) => !/status of 4\d\d/.test(item))
  expect(real, "console and page errors").toEqual([])
})

async function signIn(page: Page, name = "Asha Rao") {
  await page.request.post("/api/auth/session", { data: { name } })
}

async function runSample(page: Page, key: string): Promise<string> {
  const response = await page.request.post(`/api/invoices/samples/${key}/process`)
  expect(response.status()).toBe(201)
  const { invoice_id: invoiceId, run_id: runId } = await response.json()
  await expect
    .poll(async () => (await (await page.request.get(`/api/runs/${runId}`)).json()).status, { timeout: 20_000 })
    .toBe("completed")
  return invoiceId
}

function stages(page: Page) {
  return page.getByRole("region", { name: "Processing pipeline" })
}

test("the dashboard shows real figures from the seeded database", async ({ page }) => {
  await page.goto("/")
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible()
  await expect(page.getByText("20 seeded, 0 live")).toBeVisible()
  await expect(page.getByText("Processing trend")).toBeVisible()
  await expect(page.getByText("Exception alerts")).toBeVisible()

  await page.getByRole("radio", { name: "Live uploads" }).click()
  await expect(page.getByText("No live uploads yet")).toBeVisible()
  await page.getByRole("radio", { name: "All data" }).click()
  await expect(page.getByText("20 seeded, 0 live")).toBeVisible()
})

test("a real PDF upload runs live through every stage to an approval", async ({ page }) => {
  await page.goto("/upload")
  await expect(page.getByText("Demo company").first()).toBeVisible()
  await page.getByLabel("Choose PDF invoices").setInputFiles(path.join(DEMO, "01_happy_path_brightline.pdf"))
  await expect(page.getByText("Ready", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Process invoice" }).click()

  await page.waitForURL(/\/runs\//)
  await expect(stages(page).getByText("Waiting").first()).toBeVisible()
  await expect(page.getByText("Live", { exact: true })).toBeVisible()

  await expect(page.getByText("Approved for payment processing").first()).toBeVisible()
  const steps = await stages(page).getByRole("heading", { level: 3 }).allTextContents()
  expect(steps).toEqual(["Read the document", "Extract the fields", "Check the data", "Decide"])
  for (const node of ["File check", "Text layer", "OCR", "Vendor", "Purchase order", "Duplicates", "Financials", "Decision"]) {
    await expect(stages(page).getByRole("button", { name: new RegExp(`^${node}`) })).toBeVisible()
  }
  await expect(stages(page).getByText("Waiting")).toHaveCount(0)
  await expect(page.getByText("Checked against Demo company")).toBeVisible()
  // With no key in the test environment the local parser reads, and says so.
  const readers = stages(page).getByRole("list", { name: "Readers, in the order they are tried" })
  await expect(readers.getByText("Local parser")).toBeVisible()
  await expect(readers.getByText("Read the fields")).toBeVisible()

  // A refresh rebuilds everything from stored events, the event log included.
  await page.reload()
  await expect(page.getByText("Approved for payment processing").first()).toBeVisible()
  await expect(stages(page).getByText("Waiting")).toHaveCount(0)
  await page.getByRole("button", { name: /Event log/ }).click()
  await expect(page.getByText(/stored events/)).toBeVisible()
  await expect(page.getByText("Reading the fields with the local parser.", { exact: false }).first()).toBeVisible()

  await page.getByRole("link", { name: "Open invoice" }).click()
  await expect(page.getByRole("heading", { name: "BL/2026-27/0612" })).toBeVisible()
  await expect(page.getByAltText("Page 1 of the invoice")).toBeVisible()
})

test("hovering a field highlights it on the document without moving the page", async ({ page }) => {
  await page.goto("/inbox?q=BL/2026-27/0612")
  await page.getByRole("link", { name: "BL/2026-27/0612" }).click()
  await expect(page.getByRole("heading", { name: "Vendor and invoice" })).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.getByRole("button", { name: /Total/ }).hover()
  const box = page.locator(".animate-flash")
  await expect(box).toBeVisible()
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
})

test("the same file under a new name is warned about, then rejected", async ({ page }) => {
  await page.goto("/upload")
  await page.getByLabel("Choose PDF invoices").setInputFiles(path.join(DEMO, "02_duplicate_renamed_copy.pdf"))
  await expect(page.getByText(/This exact file was submitted before/)).toBeVisible()
  await page.getByRole("button", { name: "Process anyway" }).click()
  await page.waitForURL(/\/runs\//)
  await expect(page.getByText("Rejected", { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/byte-for-byte identical/).first()).toBeVisible()
})

test("an upload that is not a PDF is refused with a clear message", async ({ page }) => {
  await page.goto("/upload")
  await page.getByLabel("Choose PDF invoices").setInputFiles({
    name: "notes.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not a pdf"),
  })
  await expect(page.getByText("Not a PDF. Only PDF invoices can be processed.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Process invoice" })).toBeDisabled()
})

test("a corrupt PDF fails visibly at the first stage", async ({ page }) => {
  await page.goto("/upload")
  await page.getByLabel("Choose PDF invoices").setInputFiles({
    name: "corrupt.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7 this is not really a pdf"),
  })
  await page.getByRole("button", { name: "Process invoice" }).click()
  await page.waitForURL(/\/runs\//)
  await expect(page.getByText("Processing stopped")).toBeVisible()
  await expect(stages(page).getByText(/damaged/)).toBeVisible()
  await expect(page.getByText(/Failed in/)).toBeVisible()
})

test("a price above tolerance is explained and needs a named override", async ({ page }) => {
  const invoiceId = await runSample(page, "D04")
  await page.goto(`/invoices/${invoiceId}`)
  await expect(page.getByRole("heading", { name: "Needs review" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "PO comparison" })).toHaveAttribute("data-state", "active")
  await expect(page.getByText("+6.5%").first()).toBeVisible()

  await page.getByRole("button", { name: "Approve" }).click()
  await page.getByLabel("Your name").fill("Asha Rao")
  await page.getByRole("button", { name: "Continue" }).click()

  const dialog = page.getByRole("dialog")
  await expect(dialog.getByText("2 checks are still flagged")).toBeVisible()
  const confirm = dialog.getByRole("button", { name: "Approve" })
  await expect(confirm).toBeDisabled()
  await dialog.getByLabel("Reason").fill("Price rise agreed with procurement.")
  await expect(confirm).toBeDisabled()
  await dialog.getByRole("checkbox").click()
  await confirm.click()

  await expect(page.getByRole("heading", { name: "Approved for payment processing" })).toBeVisible()
  await expect(page.getByText(/overriding 2 flagged checks/)).toBeVisible()
  await page.getByRole("tab", { name: "History" }).click()
  await expect(page.getByText("Asha Rao approved over 2 flagged checks", { exact: false })).toBeVisible()
})

test("a scan with an unreadable number is corrected, re-validated, then confirmed", async ({ page }) => {
  await signIn(page)
  const invoiceId = await runSample(page, "D06")
  await page.goto(`/invoices/${invoiceId}`)
  await expect(page.getByRole("heading", { name: "Invoice number not readable" })).toBeVisible()
  await expect(page.getByText(/Could not read the invoice number/).first()).toBeVisible()

  await page.getByRole("button", { name: "Correct data" }).click()
  await page.getByLabel("Invoice number").fill("EFM/BLR/1056")
  await page.getByRole("button", { name: "Save and re-validate" }).click()

  await page.waitForURL(/\/runs\//)
  await expect(page.getByRole("heading", { name: "Re-validating corrections" })).toBeVisible()
  await expect(page.getByText("All checks pass. Your confirmation is needed.")).toBeVisible()
  await expect(stages(page).getByText("Not re-run", { exact: true })).toHaveCount(4)
  await expect(stages(page).getByText("Not re-run: the corrected values are used.")).toBeVisible()

  await page.getByRole("link", { name: "Review invoice" }).click()
  await expect(page.getByRole("heading", { name: "Ready for your approval" })).toBeVisible()
  await page.getByRole("button", { name: "Approve" }).click()
  const dialog = page.getByRole("dialog")
  await expect(dialog.getByText("still flagged")).toHaveCount(0)
  await dialog.getByLabel("Reason").fill("Number confirmed with the vendor.")
  await dialog.getByRole("button", { name: "Approve" }).click()
  await expect(page.getByRole("heading", { name: "Approved for payment processing" })).toBeVisible()
})

test("split invoices pass, and over-billing a used PO cannot be forced through", async ({ page }) => {
  await signIn(page)
  await runSample(page, "D08")
  const second = await runSample(page, "D09")
  await page.goto(`/invoices/${second}`)
  await expect(page.getByRole("heading", { name: "Approved for payment processing" })).toBeVisible()

  const third = await runSample(page, "D10")
  await page.goto(`/invoices/${third}`)
  await expect(page.getByRole("heading", { name: "Needs review" })).toBeVisible()
  await expect(page.getByText(/Exceeds the quantity left on the PO/).first()).toBeVisible()

  await page.getByRole("button", { name: "Approve" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByRole("checkbox").click()
  await dialog.getByLabel("Reason").fill("Trying to force it.")
  await dialog.getByRole("button", { name: "Approve" }).click()
  await expect(dialog.getByRole("alert")).toContainText("cannot be approved")
  await dialog.getByRole("button", { name: "Cancel" }).click()
  await expect(page.getByRole("heading", { name: "Needs review" })).toBeVisible()
})

test("the inbox searches, filters, sorts and paginates", async ({ page }) => {
  await page.goto("/inbox")
  const rows = page.locator("tbody tr")
  await expect(rows).toHaveCount(15)

  await page.getByLabel("Search this list").fill("Alpenwerk")
  await expect(rows.first()).toContainText("Alpenwerk")
  await expect(page).toHaveURL(/q=Alpenwerk/)
  await page.getByRole("button", { name: "Clear" }).click()

  await page.getByRole("radio", { name: "Rejected" }).click()
  await expect(page.locator("tbody tr").first()).toContainText("Rejected")
  await page.getByRole("radio", { name: "All" }).click()

  await page.getByRole("button", { name: "Total" }).click()
  await expect(page).toHaveURL(/sort=total_amount/)
  await page.getByRole("button", { name: "Next page" }).click()
  await expect(page.getByText("Page 2 of")).toBeVisible()
})

test("exceptions can be filtered, opened and resolved", async ({ page }) => {
  await signIn(page)
  await page.goto("/exceptions")
  await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible()
  await page.getByRole("button", { name: /Vendor mismatches/ }).click()
  await page.getByRole("button", { name: "Resolve" }).first().click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Resolution note").fill("Checked with the vendor team.")
  await dialog.getByRole("button", { name: "Resolve" }).click()
  await expect(page.getByText("Exception resolved")).toBeVisible()
  await page.getByRole("radio", { name: "Resolved" }).click()
  await expect(page.getByText(/Resolved by Asha Rao/).first()).toBeVisible()
})

test("a CSV import previews, refuses bad rows, then commits good ones", async ({ page }) => {
  await signIn(page)
  await page.goto("/import")
  const header = "vendor_id,name,tax_id,address,country,allowed_currencies,status,payment_terms_days,contact_email"

  await page.getByLabel("Choose a CSV file").setInputFiles({
    name: "bad.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(`${header}\nVEN-001,Clash,,x,IN,INR,approved,30,\n`),
  })
  await expect(page.getByText("VEN-001 already exists.")).toBeVisible()
  await expect(page.getByRole("button", { name: /Import 1 record/ })).toBeDisabled()
  await page.getByRole("button", { name: "Remove file" }).click()

  await page.getByLabel("Choose a CSV file").setInputFiles({
    name: "good.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(`${header}\nVEN-201,Fresh Supplies Pvt. Ltd.,29DEMOA0201A1Z1,1 Road,IN,INR,approved,30,\n`),
  })
  await expect(page.getByText("All 1 rows are valid")).toBeVisible()
  await page.getByRole("button", { name: /Import 1 record/ }).click()
  await expect(page.getByText("1 records were imported in one transaction.")).toBeVisible()

  await page.goto("/vendors")
  await expect(page.getByRole("button", { name: "Fresh Supplies Pvt. Ltd." })).toBeVisible()
})

test("vendors and purchase orders show balances and their invoices", async ({ page }) => {
  await page.goto("/purchase-orders")
  await page.getByLabel("Search purchase orders").fill("PO-2026-0207")
  await page.getByRole("link", { name: "PO-2026-0207" }).click()
  await expect(page.getByRole("heading", { name: "PO-2026-0207" })).toBeVisible()
  await expect(page.getByText("RE-2026-4471")).toBeVisible()
  await expect(page.getByText("RE-2026-4519")).toBeVisible()
})

test("the audit trail is populated and its hash chain is intact", async ({ page }) => {
  await page.goto("/audit")
  await expect(page.getByText(/Hash chain intact/)).toBeVisible()
  await expect(page.getByText("Asha Rao approved the invoice for payment processing.").first()).toBeVisible()
})

test("analytics plots real values and every chart has a table view", async ({ page }) => {
  await page.goto("/analytics")
  await expect(page.getByRole("heading", { name: "Analytics" })).toBeVisible()
  await expect(page.locator(".recharts-layer path, .recharts-bar-rectangle").first()).toBeVisible()
  const ticks = await page.locator(".recharts-yAxis-tick-labels text, .recharts-cartesian-axis-tick-value").allTextContents()
  expect(ticks.length).toBeGreaterThan(4)
  await page.getByRole("radio", { name: "Table" }).first().click()
  await expect(page.getByRole("columnheader", { name: "Needs review" })).toBeVisible()
})

test("a spreadsheet becomes a company dataset, and its invoices get that company's decisions", async ({ page }) => {
  await signIn(page)
  await page.goto("/upload")
  await page.getByRole("button", { name: "Upload a spreadsheet" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Choose an Excel workbook").setInputFiles({
    name: "broken.xlsx",
    mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: Buffer.from("not really a workbook"),
  })
  await expect(dialog.getByText(/could not be read as an Excel workbook/)).toBeVisible()
  await expect(dialog.getByRole("button", { name: "Create dataset" })).toBeDisabled()

  await dialog.getByRole("button", { name: "Replace" }).click()
  await dialog.getByLabel("Choose an Excel workbook").setInputFiles(CLIENT_WORKBOOK)
  await expect(dialog.getByText("Every row is valid. Name the dataset to create it.")).toBeVisible()
  await dialog.getByLabel("Dataset name").fill("Sample client")
  await dialog.getByRole("button", { name: "Create dataset" }).click()
  await expect(page.getByText("Sample client is ready")).toBeVisible()
  await expect(page.getByRole("button", { name: /Procurement data: Sample client/ })).toBeVisible()
  await expect(page.getByText("3 vendors · 2 purchase orders · 6 PO lines", { exact: false })).toBeVisible()

  // The same happy-path invoice, checked against this company's lower toner price.
  const row = page.getByRole("listitem").filter({ hasText: "Happy path" })
  await row.getByRole("button", { name: "Run" }).click()
  await page.waitForURL(/\/runs\//)
  await expect(page.getByText("Checked against Sample client")).toBeVisible()
  await expect(page.getByText("Needs review", { exact: true }).first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText(/INR 3,900.00 on the PO/).first()).toBeVisible()

  // Lists follow the dataset in use, and switching back restores the demo company.
  await page.goto("/vendors")
  await expect(page.getByText("SUP-101")).toBeVisible()
  await page.getByRole("button", { name: /Procurement data: Sample client/ }).click()
  await page.getByRole("menuitem", { name: /Demo company/ }).click()
  await expect(page.getByText("VEN-001")).toBeVisible()
  await page.goto("/import")
  await expect(page.getByText("Sample client")).toBeVisible()
  await expect(page.getByRole("button", { name: "Delete Sample client" })).toHaveCount(0)
})

test("several invoices upload as a batch and each is followed to its decision", async ({ page }) => {
  await page.goto("/upload")
  await page
    .getByLabel("Choose PDF invoices")
    .setInputFiles([path.join(DEMO, "03_partial_po_match_helix.pdf"), path.join(DEMO, "07_scanned_clean_cobalt.pdf")])
  await expect(page.getByText("Ready", { exact: true })).toHaveCount(2)
  await page.getByRole("button", { name: "Process 2 invoices" }).click()
  await expect(page.getByText("Batch complete")).toBeVisible({ timeout: 30_000 })
  await expect(page.getByText(/2 of 2 decided · 1 approved, 1 to review/)).toBeVisible()
})

test("settings report state and never show a secret", async ({ page }) => {
  await page.goto("/settings")
  await expect(page.getByText("No key configured")).toBeVisible()
  await expect(page.getByText("gemini-3.6-flash")).toBeVisible()
  await expect(page.getByRole("button", { name: "Test connection" })).toBeDisabled()
})

test("with reduced motion the run still completes and nothing is held back", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, reducedMotion: "reduce", viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  const response = await page.request.post("/api/invoices/samples/D05/process")
  const { run_id: runId } = await response.json()
  await page.goto(`/runs/${runId}`)
  await expect(page.getByText("Approved for payment processing").first()).toBeVisible()
  await context.close()
})

const PAGES = ["/", "/inbox", "/upload", "/exceptions", "/vendors", "/purchase-orders", "/import", "/audit", "/analytics", "/settings"]
const WIDTHS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "laptop", width: 1100, height: 760 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "phone", width: 390, height: 844 },
]

for (const viewport of WIDTHS) {
  test(`no page overflows or errors at ${viewport.name} width`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height })
    const invoices = await (await page.request.get("/api/invoices?status=NEEDS_REVIEW&page_size=1")).json()
    const run = await (await page.request.get(`/api/invoices/${invoices.items[0].id}`)).json()
    const pages = [...PAGES, `/invoices/${invoices.items[0].id}`, `/runs/${run.runs[0].id}`]
    for (const route of pages) {
      await page.goto(route)
      await page.waitForLoadState("networkidle")
      await page.waitForTimeout(700)
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(overflow, `horizontal overflow on ${route}`).toBeLessThanOrEqual(1)
      const name = route.replace(/\W+/g, "_").slice(0, 24) || "home"
      await page.screenshot({ path: path.join(SHOTS, viewport.name, `${name}.png`), fullPage: true })
    }
  })
}
