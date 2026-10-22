"use client";

import { FileSearch } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { Evidence } from "./types";

export const confidenceLevel = (c: number) => (c >= 0.8 ? "High" : c >= 0.5 ? "Medium" : "Low");

// Where a crawled field came from: the page and the words it was read from.
export function EvidencePopover({
  field,
  evidence,
  confidence,
}: {
  field: string;
  evidence: Evidence;
  confidence: number;
}) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        {/* Named by its content, not aria-label, so it isn't taken for the field's own label. */}
        <Button type="button" variant="ghost" size="sm">
          <FileSearch aria-hidden />
          <span aria-hidden>Evidence</span>
          <span className="sr-only">{`Evidence for ${field}`}</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="flex max-w-xs flex-col gap-2">
        <p className="text-caption text-muted-foreground">From</p>
        <p className="text-caption break-all">{evidence.url}</p>
        <blockquote className="text-body">{evidence.snippet}</blockquote>
        <p className="text-caption text-muted-foreground tabular-nums">
          {`${confidenceLevel(confidence)} confidence (${confidence.toFixed(2)})`}
        </p>
      </PopoverContent>
    </Popover>
  );
}
