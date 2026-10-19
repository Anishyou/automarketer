"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { Switch as SwitchPrimitive } from "radix-ui";

function Switch({ className, ...props }: React.ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      className={cn(
        "peer inline-flex h-6 w-10 shrink-0 items-center rounded-full border border-input bg-secondary p-px transition-colors duration-(--duration-fast) ease-standard disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive data-checked:border-primary data-checked:bg-primary",
        className,
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="block size-5 rounded-full bg-background shadow-popover transition-transform duration-(--duration-fast) ease-standard data-checked:translate-x-4 dark:bg-primary-foreground"
      />
    </SwitchPrimitive.Root>
  );
}

export { Switch };
