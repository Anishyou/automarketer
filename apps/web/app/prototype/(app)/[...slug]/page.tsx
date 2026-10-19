import type { Metadata } from "next";
import Link from "next/link";
import { PencilRuler } from "lucide-react";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Not designed yet · AutoMarketer" };

// Any prototype route a design job has not built yet. Specific routes take precedence.
export default function NotDesignedYet() {
  return (
    <div className="flex flex-col items-center gap-4 py-16 text-center">
      <PencilRuler className="size-8 text-muted-foreground" aria-hidden />
      <h1 className="text-title">This screen isn&apos;t designed yet</h1>
      <Button asChild>
        <Link href="/prototype">Back to prototype</Link>
      </Button>
    </div>
  );
}
