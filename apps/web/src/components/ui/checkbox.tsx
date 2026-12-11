import * as React from "react"
import { cn } from '@/lib/utils'
import { CheckIcon } from "lucide-react"
import { Checkbox as CheckboxPrimitive } from "radix-ui"

function Checkbox({
  className,
  ...props
}: React.ComponentProps<typeof CheckboxPrimitive.Root>) {
  return (
    <CheckboxPrimitive.Root
      data-slot="checkbox"
      className={cn(
        "peer grid size-[44px] shrink-0 place-items-center rounded-md transition-shadow outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-destructive/20",
        className
      )}
      {...props}
    >
      <span className="grid size-5 place-items-center rounded-sm border border-input">
        <CheckboxPrimitive.Indicator
          data-slot="checkbox-indicator"
          className="grid size-5 place-content-center rounded-sm bg-primary text-primary-foreground"
        >
          <CheckIcon className="size-4" aria-hidden="true" />
        </CheckboxPrimitive.Indicator>
      </span>
    </CheckboxPrimitive.Root>
  )
}

export { Checkbox }
