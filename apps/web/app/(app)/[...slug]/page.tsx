import type { Metadata } from "next";
import { PencilRuler } from "lucide-react";

export const metadata: Metadata = { title: "Not built yet · AutoMarketer" };

// Any app route a later job has not built yet. The shell nav is the way on.
export default function NotBuiltYet() {
  return (
    <div className="flex flex-col items-center gap-4 py-16 text-center">
      <PencilRuler className="size-8 text-muted-foreground" aria-hidden />
      <h1 className="text-title">This screen isn&apos;t built yet</h1>
    </div>
  );
}
