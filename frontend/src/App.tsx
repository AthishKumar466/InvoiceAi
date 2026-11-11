import { lazy, Suspense } from "react"
import { Route, Routes } from "react-router-dom"
import { AppShell } from "@/components/layout/AppShell"
import { Skeleton } from "@/components/shared/primitives"
import { DatasetProvider } from "@/hooks/useDataset"
import { useSession } from "@/hooks/useReviewer"
import SignInPage from "@/pages/SignIn"

const Overview = lazy(() => import("@/pages/Overview"))
const Inbox = lazy(() => import("@/pages/Inbox"))
const Upload = lazy(() => import("@/pages/Upload"))
const Run = lazy(() => import("@/pages/Run"))
const InvoiceDetail = lazy(() => import("@/pages/InvoiceDetail"))
const Exceptions = lazy(() => import("@/pages/Exceptions"))
const Vendors = lazy(() => import("@/pages/Vendors"))
const PurchaseOrders = lazy(() => import("@/pages/PurchaseOrders"))
const PurchaseOrderDetail = lazy(() => import("@/pages/PurchaseOrderDetail"))
const DataImport = lazy(() => import("@/pages/DataImport"))
const Audit = lazy(() => import("@/pages/Audit"))
const Analytics = lazy(() => import("@/pages/Analytics"))
const Settings = lazy(() => import("@/pages/Settings"))
const NotFound = lazy(() => import("@/pages/NotFound"))

function PageFallback() {
  return (
    <div aria-busy="true" aria-label="Loading page">
      <Skeleton className="mb-2 h-7 w-48" />
      <Skeleton className="mb-6 h-4 w-72" />
      <Skeleton className="h-64 w-full rounded-lg" />
    </div>
  )
}

export default function App() {
  const { data: session, isLoading } = useSession()
  if (isLoading) return null
  if (session?.access_required && !session.authenticated) return <SignInPage />
  return (
    <DatasetProvider>
    <AppShell>
      <Suspense fallback={<PageFallback />}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/inbox" element={<Inbox />} />
          <Route path="/upload" element={<Upload />} />
          <Route path="/runs/:runId" element={<Run />} />
          <Route path="/invoices/:invoiceId" element={<InvoiceDetail />} />
          <Route path="/exceptions" element={<Exceptions />} />
          <Route path="/vendors" element={<Vendors />} />
          <Route path="/purchase-orders" element={<PurchaseOrders />} />
          <Route path="/purchase-orders/:poId" element={<PurchaseOrderDetail />} />
          <Route path="/import" element={<DataImport />} />
          <Route path="/audit" element={<Audit />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </AppShell>
    </DatasetProvider>
  )
}
