"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { CircleCheck } from "lucide-react";
import { RadioGroup as RadioGroupPrimitive } from "radix-ui";

// One of a few options that each need a sentence, laid out as choice cards.
function RadioGroup({
  className,
  ...props
}: React.ComponentProps<typeof RadioGroupPrimitive.Root>) {
  return (
    <RadioGroupPrimitive.Root
      data-slot="radio-group"
      className={cn("grid gap-3", className)}
      {...props}
    />
  );
}

function RadioGroupItem({
  className,
  title,
  description,
  ...props
}: Omit<React.ComponentProps<typeof RadioGroupPrimitive.Item>, "title" | "children"> & {
  title: string;
  description?: string;
}) {
  return (
    <RadioGroupPrimitive.Item
      data-slot="radio-group-item"
      className={cn(
        "group/radio relative flex min-h-16 flex-col items-start gap-1 rounded-lg border border-input bg-background p-4 pr-10 text-left transition-colors duration-(--duration-fast) ease-standard hover:bg-card disabled:pointer-events-none disabled:opacity-50 data-checked:border-2 data-checked:border-primary data-checked:p-[15px] data-checked:pr-[39px]",
        className,
      )}
      {...props}
      // Arrow keys move focus and should select. Radix selects only while the key is still down,
      // which a quick press misses, so a focused unchecked card selects itself. Tab always lands
      // on the checked card, so this never fires from Tab in a group that has a value.
      onFocus={(e) => {
        props.onFocus?.(e);
        if (e.currentTarget.dataset.state === "unchecked") e.currentTarget.click();
      }}
    >
      <span className="text-body font-medium">{title}</span>
      {description && <span className="text-caption text-muted-foreground">{description}</span>}
      <RadioGroupPrimitive.Indicator className="absolute top-3.5 right-3.5 text-link">
        <CircleCheck className="size-5" aria-hidden />
      </RadioGroupPrimitive.Indicator>
    </RadioGroupPrimitive.Item>
  );
}

export { RadioGroup, RadioGroupItem };
