"use client";

import { Quote } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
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
      <Tooltip>
        <TooltipTrigger asChild>
          <PopoverTrigger asChild>
            {/* Named by its content, not aria-label, so it isn't taken for the field's own label. */}
            <Button type="button" variant="ghost" size="icon" className="lg:size-8">
              <Quote aria-hidden />
              <span className="sr-only">{`Evidence for ${field}`}</span>
            </Button>
          </PopoverTrigger>
        </TooltipTrigger>
        <TooltipContent>Evidence</TooltipContent>
      </Tooltip>
      <PopoverContent align="end" className="flex max-w-xs flex-col gap-3">
        <p className="text-caption break-all text-muted-foreground">{evidence.url}</p>
        <blockquote className="border-l-2 border-border pl-3 text-body">
          {evidence.snippet}
        </blockquote>
        <p className="text-caption text-muted-foreground tabular-nums">
          {`${confidenceLevel(confidence)} confidence (${confidence.toFixed(2)})`}
        </p>
      </PopoverContent>
    </Popover>
  );
}

// The confidence text and the Evidence trigger as one right-aligned cluster. Quiet when high,
// a warning badge when low; edited and manual fields say so and have no evidence.
export function ConfidenceNote({
  field,
  state,
  confidence,
  evidence,
}: {
  field: string;
  state: "edited" | "manual" | "low" | "crawled";
  confidence: number;
  evidence: Evidence | null;
}) {
  return (
    <div className="flex items-center gap-1">
      {state === "edited" ? (
        <span className="text-caption text-muted-foreground">Edited by you</span>
      ) : state === "manual" ? (
        <span className="text-caption text-muted-foreground">Added by you</span>
      ) : state === "low" ? (
        <Badge variant="warning">Low confidence</Badge>
      ) : (
        <span className="text-caption text-muted-foreground">
          {`${confidenceLevel(confidence)} confidence`}
        </span>
      )}
      {state !== "manual" && evidence && (
        <EvidencePopover field={field} evidence={evidence} confidence={confidence} />
      )}
    </div>
  );
}
