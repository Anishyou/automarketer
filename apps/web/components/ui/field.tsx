import * as React from "react";
import { cn } from "@/lib/utils";
import { CircleAlert } from "lucide-react";

// A label, its control and the helper or error text under it, 8 px apart.
function Field({
  className,
  disabled,
  ...props
}: React.ComponentProps<"div"> & { disabled?: boolean }) {
  return (
    <div
      data-slot="field"
      data-disabled={disabled || undefined}
      className={cn("group flex w-full max-w-sm flex-col gap-2", className)}
      {...props}
    />
  );
}

function FieldDescription({ className, ...props }: React.ComponentProps<"p">) {
  return (
    <p
      data-slot="field-description"
      className={cn("text-caption text-muted-foreground", className)}
      {...props}
    />
  );
}

function FieldError({ className, children, ...props }: React.ComponentProps<"p">) {
  return (
    <p
      data-slot="field-error"
      className={cn("flex items-start gap-1 text-caption text-destructive", className)}
      {...props}
    >
      <CircleAlert className="mt-px size-4 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export { Field, FieldDescription, FieldError };
