"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { Check } from "lucide-react";
import { ToggleGroup as ToggleGroupPrimitive } from "radix-ui";

// Filter and day chips. A row scrolls inside itself on a phone, never the page.
function ToggleGroup({
  className,
  ...props
}: React.ComponentProps<typeof ToggleGroupPrimitive.Root>) {
  return (
    <ToggleGroupPrimitive.Root
      data-slot="toggle-group"
      data-type={props.type}
      className={cn(
        "group/toggle-group flex max-w-full gap-2 overflow-x-auto p-0.5 [scrollbar-width:none]",
        className,
      )}
      {...props}
    />
  );
}

function ToggleGroupItem({
  className,
  children,
  ...props
}: React.ComponentProps<typeof ToggleGroupPrimitive.Item>) {
  return (
    <ToggleGroupPrimitive.Item
      data-slot="toggle-group-item"
      className={cn(
        "group/toggle inline-flex h-11 shrink-0 items-center justify-center gap-1.5 rounded-full bg-secondary px-4 text-body font-medium whitespace-nowrap text-secondary-foreground transition-colors duration-(--duration-fast) ease-standard select-none hover:bg-[color-mix(in_oklch,var(--secondary),var(--foreground)_5%)] disabled:pointer-events-none disabled:opacity-50 data-[state=on]:bg-foreground data-[state=on]:text-background lg:h-8 lg:px-3 lg:text-caption [&_svg]:size-4 [&_svg]:shrink-0",
        className,
      )}
      {...props}
    >
      <Check
        aria-hidden
        className="hidden group-data-[type=multiple]/toggle-group:group-data-[state=on]/toggle:block"
      />
      {children}
    </ToggleGroupPrimitive.Item>
  );
}

export { ToggleGroup, ToggleGroupItem };
