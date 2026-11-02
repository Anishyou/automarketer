"use client";

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";
import { X } from "lucide-react";
import { Dialog as SheetPrimitive } from "radix-ui";
import { Button } from "@/components/ui/button";

const bottom =
  "inset-x-0 bottom-0 max-h-[85vh] rounded-t-xl border-t pb-[calc(24px+env(safe-area-inset-bottom))] data-open:slide-in-from-bottom data-closed:slide-out-to-bottom";
const right =
  "inset-y-0 right-0 h-full w-full max-w-sm border-l data-open:slide-in-from-right data-closed:slide-out-to-right";

const sheetVariants = cva(
  "fixed z-50 flex flex-col gap-4 overflow-y-auto bg-popover p-6 text-popover-foreground shadow-overlay duration-(--duration-slow) ease-standard data-open:animate-in data-closed:animate-out",
  {
    variants: {
      side: {
        bottom,
        right,
        // bottom below lg, right at lg+
        auto: `${bottom} lg:inset-x-auto lg:right-0 lg:inset-y-0 lg:h-full lg:max-h-none lg:w-full lg:max-w-sm lg:rounded-none lg:border-t-0 lg:border-l lg:pb-6 lg:data-open:slide-in-from-right lg:data-closed:slide-out-to-right`,
      },
    },
    defaultVariants: {
      side: "auto",
    },
  },
);

function Sheet(props: React.ComponentProps<typeof SheetPrimitive.Root>) {
  return <SheetPrimitive.Root data-slot="sheet" {...props} />;
}

function SheetTrigger(props: React.ComponentProps<typeof SheetPrimitive.Trigger>) {
  return <SheetPrimitive.Trigger data-slot="sheet-trigger" {...props} />;
}

function SheetClose(props: React.ComponentProps<typeof SheetPrimitive.Close>) {
  return <SheetPrimitive.Close data-slot="sheet-close" {...props} />;
}

function SheetContent({
  className,
  children,
  side = "auto",
  ...props
}: React.ComponentProps<typeof SheetPrimitive.Content> & VariantProps<typeof sheetVariants>) {
  return (
    <SheetPrimitive.Portal>
      <SheetPrimitive.Overlay
        data-slot="sheet-overlay"
        className="fixed inset-0 z-50 bg-scrim duration-(--duration-slow) ease-standard data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0"
      />
      <SheetPrimitive.Content
        data-slot="sheet-content"
        data-side={side}
        className={cn(sheetVariants({ side }), className)}
        {...props}
      >
        {side !== "right" && (
          <div
            aria-hidden
            className={cn(
              "mx-auto -mt-3 mb-1 h-[5px] w-9 shrink-0 rounded-full bg-border",
              side === "auto" && "lg:hidden",
            )}
          />
        )}
        {children}
      </SheetPrimitive.Content>
    </SheetPrimitive.Portal>
  );
}

// Title, optional description, and the Close button.
function SheetHeader({ className, children, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="sheet-header" className={cn("flex items-start gap-2", className)} {...props}>
      <div className="flex min-w-0 flex-1 flex-col gap-2">{children}</div>
      <SheetPrimitive.Close asChild>
        <Button variant="ghost" size="icon" className="-mt-2 -mr-2" aria-label="Close">
          <X aria-hidden />
        </Button>
      </SheetPrimitive.Close>
    </div>
  );
}

function SheetTitle({ className, ...props }: React.ComponentProps<typeof SheetPrimitive.Title>) {
  return (
    <SheetPrimitive.Title
      data-slot="sheet-title"
      className={cn("text-headline", className)}
      {...props}
    />
  );
}

function SheetDescription({
  className,
  ...props
}: React.ComponentProps<typeof SheetPrimitive.Description>) {
  return (
    <SheetPrimitive.Description
      data-slot="sheet-description"
      className={cn("text-body text-muted-foreground", className)}
      {...props}
    />
  );
}

export { Sheet, SheetClose, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger };
