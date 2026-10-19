"use client";

import * as React from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { DARK_QUERY, readThemeChoice, storeThemeChoice, type ThemeChoice } from "./theme";

const choices = [
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "system", label: "System", Icon: Monitor },
] as const;

export function ThemeMenu() {
  // null until mounted: the server cannot know the stored choice.
  const [choice, setChoice] = React.useState<ThemeChoice | null>(null);

  React.useEffect(() => setChoice(readThemeChoice()), []);

  React.useEffect(() => {
    if (!choice) return;
    const media = window.matchMedia(DARK_QUERY);
    const apply = () =>
      document.documentElement.classList.toggle(
        "dark",
        choice === "dark" || (choice === "system" && media.matches),
      );
    apply();
    if (choice !== "system") return;
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [choice]);

  const choose = (value: string) => {
    const next = value as ThemeChoice;
    storeThemeChoice(next);
    setChoice(next);
  };

  const Icon = choices.find((c) => c.value === choice)?.Icon ?? Monitor;

  return (
    <DropdownMenu>
      <Tooltip>
        <TooltipTrigger asChild>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Theme">
              <Icon className="size-5" aria-hidden />
            </Button>
          </DropdownMenuTrigger>
        </TooltipTrigger>
        <TooltipContent>Theme</TooltipContent>
      </Tooltip>
      <DropdownMenuContent align="end">
        <DropdownMenuRadioGroup value={choice ?? "system"} onValueChange={choose}>
          {choices.map(({ value, label, Icon: ItemIcon }) => (
            <DropdownMenuRadioItem key={value} value={value}>
              <ItemIcon aria-hidden />
              {label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
