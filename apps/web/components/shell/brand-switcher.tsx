"use client";

import * as React from "react";
import { ChevronsUpDown } from "lucide-react";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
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
import { initials } from "@/lib/utils";
import type { ShellBrand, ShellWorkspace } from "./app-shell";

// Initials come from CSS so a menu item's text is exactly the brand name.
function BrandMark({ name }: { name: string }) {
  return (
    <Avatar size="sm" shape="square" aria-hidden>
      <AvatarFallback
        data-initials={initials(name)}
        className="before:content-[attr(data-initials)]"
      />
    </Avatar>
  );
}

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
          className="h-11 min-w-0 flex-1 shrink justify-start px-2 lg:h-9 lg:flex-none"
        >
          <BrandMark name={current.name} />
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
                <DropdownMenuRadioItem key={brand.id} value={brand.id}>
                  <BrandMark name={brand.name} />
                  <span className="truncate">{brand.name}</span>
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </React.Fragment>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
