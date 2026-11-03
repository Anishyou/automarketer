"use client";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";

// A page inside the shell that throws: the shell stays, the page area shows this.
export default function AppRouteError({ reset }: { error: Error; reset: () => void }) {
  return (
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
  );
}
