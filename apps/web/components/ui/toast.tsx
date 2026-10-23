"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { CircleAlert, CircleCheck, X } from "lucide-react";
import { Toast as ToastPrimitive } from "radix-ui";
import { Button } from "@/components/ui/button";

type ToastOptions = {
  title: string;
  description?: string;
  variant?: "default" | "success" | "error";
  action?: { label: string; altText: string; onClick?: () => void };
};

const ToastContext = React.createContext<{ show: (toast: ToastOptions) => void } | null>(null);

function useToast() {
  const context = React.useContext(ToastContext);
  if (!context) throw new Error("useToast must be used inside <Toaster>");
  return context;
}

// Mounted once by the app shell: holds the toasts and renders the viewport.
function Toaster({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = React.useState<(ToastOptions & { id: number })[]>([]);
  const nextId = React.useRef(0);
  const show = React.useCallback((toast: ToastOptions) => {
    nextId.current += 1;
    setToasts((current) => [...current, { ...toast, id: nextId.current }]);
  }, []);
  const remove = (id: number) => setToasts((current) => current.filter((t) => t.id !== id));
  const value = React.useMemo(() => ({ show }), [show]);

  return (
    <ToastContext.Provider value={value}>
      <ToastPrimitive.Provider duration={5000} swipeDirection="right">
        {children}
        {toasts.map(({ id, title, description, variant = "default", action }) => (
          <ToastPrimitive.Root
            key={id}
            data-slot="toast"
            data-variant={variant}
            onOpenChange={(open) => !open && remove(id)}
            className="flex items-start gap-3 rounded-lg border bg-popover p-4 text-popover-foreground shadow-popover duration-(--duration-base) ease-standard data-open:animate-in data-open:fade-in-0 data-open:slide-in-from-bottom-4 data-closed:animate-out data-closed:fade-out-0 data-[swipe=end]:translate-x-(--radix-toast-swipe-end-x) data-[swipe=move]:translate-x-(--radix-toast-swipe-move-x)"
          >
            {variant === "success" && (
              <CircleCheck className="mt-0.5 size-5 shrink-0 text-success" aria-hidden />
            )}
            {variant === "error" && (
              <CircleAlert className="mt-0.5 size-5 shrink-0 text-destructive" aria-hidden />
            )}
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <ToastPrimitive.Title className="text-body font-medium">{title}</ToastPrimitive.Title>
              {description && (
                <ToastPrimitive.Description className="text-caption text-muted-foreground">
                  {description}
                </ToastPrimitive.Description>
              )}
            </div>
            {action && (
              <ToastPrimitive.Action altText={action.altText} asChild>
                <Button variant="secondary" size="sm" onClick={action.onClick}>
                  {action.label}
                </Button>
              </ToastPrimitive.Action>
            )}
            <ToastPrimitive.Close asChild>
              <Button variant="ghost" size="icon" className="-my-2 -mr-2" aria-label="Close">
                <X aria-hidden />
              </Button>
            </ToastPrimitive.Close>
          </ToastPrimitive.Root>
        ))}
        <ToastPrimitive.Viewport
          className={cn(
            "fixed inset-x-4 bottom-[calc(80px+env(safe-area-inset-bottom))] z-50 flex flex-col gap-2 outline-none",
            "lg:inset-x-auto lg:right-6 lg:bottom-6 lg:w-96",
            // A screen whose actions sit bottom-right asks for top-centre with data-toasts="top".
            "lg:[html:has([data-toasts=top])_&]:top-20 lg:[html:has([data-toasts=top])_&]:right-auto lg:[html:has([data-toasts=top])_&]:bottom-auto lg:[html:has([data-toasts=top])_&]:left-1/2 lg:[html:has([data-toasts=top])_&]:-translate-x-1/2",
          )}
        />
      </ToastPrimitive.Provider>
    </ToastContext.Provider>
  );
}

export { Toaster, useToast, type ToastOptions };
