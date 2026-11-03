"use client";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";

// Catches render errors in every route. The error's text never reaches the page.
export default function RouteError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-16">
      <Banner
        variant="danger"
        title="This page didn't load"
        description="Something went wrong on our side. Try again, or come back later."
        action={
          <Button variant="secondary" size="sm" onClick={reset}>
            Try again
          </Button>
        }
      />
    </main>
  );
}
