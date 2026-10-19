import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";
import { CircleAlert, Info, TriangleAlert, X } from "lucide-react";
import { Button } from "@/components/ui/button";

const bannerVariants = cva("flex gap-3 rounded-lg p-4 text-foreground", {
  variants: {
    variant: {
      info: "bg-primary-subtle [&_[data-slot=banner-icon]]:text-link",
      warning: "bg-warning-subtle [&_[data-slot=banner-icon]]:text-warning",
      danger: "bg-destructive-subtle [&_[data-slot=banner-icon]]:text-destructive",
    },
  },
  defaultVariants: {
    variant: "info",
  },
});

const icons = { info: Info, warning: TriangleAlert, danger: CircleAlert };

// Inline alert for things the user must act on (offline, timeout, errors). Text stays foreground.
function Banner({
  className,
  variant = "info",
  title,
  description,
  action,
  onDismiss,
  ...props
}: Omit<React.ComponentProps<"div">, "title"> &
  VariantProps<typeof bannerVariants> & {
    title: string;
    description?: string;
    action?: React.ReactNode;
    onDismiss?: () => void;
  }) {
  const Icon = icons[variant ?? "info"];
  return (
    <div
      data-slot="banner"
      data-variant={variant}
      role={variant === "danger" ? "alert" : "status"}
      className={cn(bannerVariants({ variant, className }))}
      {...props}
    >
      <Icon data-slot="banner-icon" className="mt-0.5 size-5 shrink-0" aria-hidden />
      <div className="flex min-w-0 flex-1 flex-col gap-3 lg:flex-row lg:items-center">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p className="text-body font-medium">{title}</p>
          {description && <p className="text-body">{description}</p>}
        </div>
        {action}
      </div>
      {onDismiss && (
        <Button
          variant="ghost"
          size="icon"
          className="-my-2 -mr-2"
          aria-label="Dismiss"
          onClick={onDismiss}
        >
          <X aria-hidden />
        </Button>
      )}
    </div>
  );
}

export { Banner, bannerVariants };
