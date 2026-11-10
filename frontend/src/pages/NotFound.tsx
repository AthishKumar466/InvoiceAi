import { FileQuestion } from "lucide-react"
import { Link } from "react-router-dom"
import { EmptyState } from "@/components/shared/primitives"
import { Button } from "@/components/ui/button"

export default function NotFound() {
  return (
    <EmptyState
      icon={FileQuestion}
      title="This page does not exist"
      description="The link may be out of date."
      action={
        <Button variant="outline" size="sm" asChild>
          <Link to="/">Back to overview</Link>
        </Button>
      }
      className="py-24"
    />
  )
}
