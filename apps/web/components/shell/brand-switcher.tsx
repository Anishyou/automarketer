"use client";

import * as React from "react";
import { ChevronsUpDown } from "lucide-react";
import { BrandMark } from "@/components/brand/brand-mark";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { ShellBrand, ShellWorkspace } from "./app-shell";

export function BrandSwitcher({
  workspaces,
  brands,
  current,
  onChoose,
}: {
  workspaces: ShellWorkspace[];
  brands: ShellBrand[];
  current: ShellBrand;
  onChoose: (brandId: string) => void;
}) {
  const groups = workspaces
    .map((workspace) => ({
      workspace,
      brands: brands.filter((b) => b.workspaceId === workspace.id),
    }))
    .filter((group) => group.brands.length > 0);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          className="h-11 min-w-0 flex-1 shrink justify-start px-2 lg:h-9 lg:flex-none lg:pr-3"
        >
          <BrandMark name={current.name} logo={current.logo} colour={current.colour} size={24} />
          <span className="sr-only">{"Switch brand, current: "}</span>
          <span className="truncate lg:max-w-56">{current.name}</span>
          <ChevronsUpDown className="text-muted-foreground" aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72">
        {groups.map(({ workspace, brands: group }, i) => (
          <React.Fragment key={workspace.id}>
            {i > 0 && <DropdownMenuSeparator />}
            <DropdownMenuLabel>{workspace.name}</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={current.id} onValueChange={onChoose}>
              {group.map((brand) => (
                // The mark sits beside the item, not in it, so an item's text is exactly the name.
                <div key={brand.id} className="relative">
                  <BrandMark
                    name={brand.name}
                    logo={brand.logo}
                    colour={brand.colour}
                    size={24}
                    className="pointer-events-none absolute top-1/2 left-2 z-10 -translate-y-1/2"
                  />
                  <DropdownMenuRadioItem value={brand.id} className="pl-10">
                    <span className="truncate">{brand.name}</span>
                  </DropdownMenuRadioItem>
                </div>
              ))}
            </DropdownMenuRadioGroup>
          </React.Fragment>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
