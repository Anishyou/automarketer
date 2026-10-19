import * as React from "react";
import { cn } from "@/lib/utils";

// Put skeletons in a container with aria-busy="true" and a visually hidden "Loading".
function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      aria-hidden
      className={cn("animate-pulse rounded-md bg-secondary", className)}
      {...props}
    />
  );
}

export { Skeleton };
