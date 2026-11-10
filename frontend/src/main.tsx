import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { MotionConfig } from "motion/react"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { Toaster } from "sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { ReviewerProvider } from "@/hooks/useReviewer"
import { ApiError } from "@/lib/api"
import App from "./App"
import "./index.css"

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
      retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 1,
    },
  },
})

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <MotionConfig reducedMotion="user">
        <TooltipProvider delayDuration={150}>
          <BrowserRouter>
            <ReviewerProvider>
              <App />
            </ReviewerProvider>
          </BrowserRouter>
          <Toaster
            position="bottom-right"
            duration={4000}
            toastOptions={{
              classNames: {
                toast: "!rounded-lg !border-line !bg-surface !text-ink !shadow-lg !font-sans !text-sm",
                description: "!text-ink-3",
                success: "[&_[data-icon]]:!text-success",
                warning: "[&_[data-icon]]:!text-warning",
                error: "[&_[data-icon]]:!text-danger",
              },
            }}
          />
        </TooltipProvider>
      </MotionConfig>
    </QueryClientProvider>
  </StrictMode>,
)
