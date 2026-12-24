"use client";

import * as React from "react";
import { FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Popover, PopoverAnchor, PopoverContent } from "@/components/ui/popover";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";

const DESKTOP = "(min-width: 1024px)";

function useDesktop() {
  return React.useSyncExternalStore(
    (notify) => {
      if (typeof window.matchMedia !== "function") return () => {};
      const media = window.matchMedia(DESKTOP);
      media.addEventListener?.("change", notify);
      return () => media.removeEventListener?.("change", notify);
    },
    () => typeof window.matchMedia === "function" && window.matchMedia(DESKTOP).matches,
    () => false,
  );
}

function focusHeading() {
  const h1 = document.querySelector<HTMLElement>("main h1") ?? document.querySelector("h1");
  if (!h1) return;
  if (!h1.hasAttribute("tabindex")) h1.setAttribute("tabindex", "-1");
  h1.focus();
}

// Closes the layer, then focuses the page h1 (or what `then` focuses) once the state rendered.
const Done = React.createContext<(then?: () => void) => void>(() => {});

// The floating pill that reaches states normal clicks can't (load error, a conflict, a failed
// upload). Render it last in main so it is the last Tab stop. It never holds the primary action.
// It sits 16 px above whatever bar the page root declares in --bottom-bar.
export function PrototypeStates({ hint, children }: { hint: string; children: React.ReactNode }) {
  const desktop = useDesktop();
  const [open, setOpen] = React.useState(false);
  const pill = React.useRef<HTMLButtonElement>(null);
  const after = React.useRef<(() => void) | null>(null);
  const done = React.useCallback((then?: () => void) => {
    after.current = then ?? focusHeading;
    setOpen(false);
  }, []);
  // Escape or Close return to the pill; a chosen state goes to the h1 (or what it filled).
  const onCloseAutoFocus = (e: Event) => {
    e.preventDefault();
    const then = after.current ?? (() => pill.current?.focus());
    after.current = null;
    // React nulls the ref on unmount; skip focusing a page that is gone (or a torn-down test DOM).
    setTimeout(() => pill.current && then());
  };

  const body = (
    <Done.Provider value={done}>
      <p className="text-caption text-muted-foreground">{hint}</p>
      <div className="flex flex-col items-start gap-3">{children}</div>
    </Done.Provider>
  );

  // One pill element at every width (it anchors the desktop Popover), so it never remounts when
  // the layout switches between the Popover and the phone Sheet.
  return (
    <Popover open={desktop && open} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <Button
          ref={pill}
          variant="secondary"
          size="sm"
          aria-haspopup="dialog"
          aria-expanded={open}
          className="fixed right-4 bottom-[calc(var(--bottom-bar,0px)+16px)] z-40 shadow-popover lg:right-6 lg:bottom-[calc(var(--bottom-bar,0px)+24px)]"
          onClick={() => setOpen(!open)}
        >
          <FlaskConical aria-hidden />
          Prototype states
        </Button>
      </PopoverAnchor>
      {desktop && (
        <PopoverContent
          align="end"
          aria-label="Prototype states"
          className="flex w-80 flex-col gap-3"
          onCloseAutoFocus={onCloseAutoFocus}
          // The pill toggles the layer itself.
          onInteractOutside={(e) => pill.current?.contains(e.target as Node) && e.preventDefault()}
        >
          <h2 className="text-body font-semibold">Prototype states</h2>
          {body}
        </PopoverContent>
      )}
      {!desktop && (
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetContent
            side="bottom"
            aria-describedby={undefined}
            onCloseAutoFocus={onCloseAutoFocus}
          >
            <SheetHeader>
              <SheetTitle>Prototype states</SheetTitle>
            </SheetHeader>
            {body}
          </SheetContent>
        </Sheet>
      )}
    </Popover>
  );
}

export function PrototypeShow<T extends string>({
  label = "Show",
  value,
  options,
  onChange,
}: {
  label?: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  const id = React.useId();
  const done = React.useContext(Done);
  return (
    <div className="flex items-center gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Select
        value={value}
        onValueChange={(v) => {
          onChange(v as T);
          done();
        }}
      >
        <SelectTrigger id={id} className="w-52">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

// Switches leave the layer open, so several can be set in a row.
export function PrototypeSwitch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const id = React.useId();
  return (
    <div className="flex min-h-11 items-center gap-2">
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
      <Label htmlFor={id}>{label}</Label>
    </div>
  );
}

// A one-off state (open the sample invite, add sample photos): runs, then closes the layer and
// focuses the h1, or whatever `focus` focuses (the field a scenario filled).
export function PrototypeAction({
  onClick,
  focus,
  ...props
}: Omit<React.ComponentProps<typeof Button>, "onClick"> & {
  onClick: () => void;
  focus?: () => void;
}) {
  const done = React.useContext(Done);
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={() => {
        onClick();
        done(focus);
      }}
      {...props}
    />
  );
}
