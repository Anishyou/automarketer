"use client";

import * as React from "react";

// Radix dialogs return focus to their Trigger. Overlays opened from state have none, so remember
// what had focus when one opened and focus it again on close (pass to onCloseAutoFocus).
export function useReturnFocus() {
  const from = React.useRef<HTMLElement | null>(null);
  return {
    remember: () => {
      from.current = document.activeElement as HTMLElement | null;
    },
    onCloseAutoFocus: (e: Event) => {
      e.preventDefault();
      from.current?.focus();
    },
  };
}
