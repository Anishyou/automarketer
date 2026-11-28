"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  CalendarDays,
  ChartColumn,
  Ellipsis,
  Images,
  Inbox,
  Settings,
  Store,
  type LucideIcon,
} from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { AccountMenu } from "./account-menu";
import { BrandSwitcher } from "./brand-switcher";
import { ThemeMenu } from "./theme-menu";

export type ShellUser = { name?: string; email: string; role: string };
export type ShellWorkspace = { id: string; name: string };
export type ShellBrand = {
  id: string;
  workspaceId: string;
  name: string;
  vertical: string;
  logo?: string | null;
  colour?: string | null;
};

type Destination = {
  key: "review" | "calendar" | "assets" | "analytics" | "brands" | "settings";
  label: string;
  Icon: LucideIcon;
};

const destinations: Destination[] = [
  { key: "review", label: "Review", Icon: Inbox },
  { key: "calendar", label: "Calendar", Icon: CalendarDays },
  { key: "assets", label: "Assets", Icon: Images },
  { key: "analytics", label: "Analytics", Icon: ChartColumn },
  { key: "brands", label: "Brands", Icon: Store },
  { key: "settings", label: "Settings", Icon: Settings },
];
const brandScoped = ["calendar", "assets", "analytics"];
const tabBarKeys = ["review", "calendar", "assets", "analytics"];
const moreKeys = ["brands", "settings"];
const tabItem =
  "flex h-14 min-w-0 flex-col items-center justify-center gap-0.5 text-caption font-medium text-muted-foreground aria-[current=page]:font-semibold aria-[current=page]:text-link";

function hrefFor(key: Destination["key"], basePath: string, brandId: string | undefined) {
  if (!brandScoped.includes(key)) return `${basePath}/${key}`;
  // With no brand yet, the brand sections lead to the brand list.
  return brandId ? `${basePath}/brands/${brandId}/${key}` : `${basePath}/brands`;
}

// The destination the path belongs to, or null (the prototype index, the styleguide).
function currentKey(path: string): Destination["key"] | null {
  const scoped = path.match(/^\/brands\/[^/]+\/(calendar|assets|analytics)(\/|$)/);
  if (scoped) return scoped[1] as Destination["key"];
  const top = path.match(/^\/(review|brands|settings)(\/|$)/);
  return top ? (top[1] as Destination["key"]) : null;
}

const ShellBrandContext = React.createContext<{ brand: ShellBrand | undefined; loading: boolean }>({
  brand: undefined,
  loading: false,
});

// The brand the switcher shows, and whether the brands are still loading (FR-M1).
export const useShellBrand = () => React.useContext(ShellBrandContext);

export function AppShell({
  user,
  workspaces,
  brands,
  brandsLoading = false,
  basePath,
  onSignOut,
  children,
}: {
  user: ShellUser;
  workspaces: ShellWorkspace[];
  brands: ShellBrand[];
  brandsLoading?: boolean;
  basePath: string;
  onSignOut?: () => void;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const path = pathname.startsWith(basePath) ? pathname.slice(basePath.length) : pathname;
  const urlBrand = path.match(/^\/brands\/([^/]+)(\/.*)?$/);
  const [pickedId, setPickedId] = React.useState(brands[0]?.id);
  const [moreOpen, setMoreOpen] = React.useState(false);

  const current: ShellBrand | undefined = urlBrand
    ? (brands.find((b) => b.id === urlBrand[1]) ?? brands[0])
    : (brands.find((b) => b.id === pickedId) ?? brands[0]);
  const active = currentKey(path);
  // A listed brand in the URL becomes the picked one, so leaving its routes keeps it.
  const listedUrlBrand = urlBrand && brands.some((b) => b.id === urlBrand[1]) ? urlBrand[1] : null;
  React.useEffect(() => {
    if (listedUrlBrand) setPickedId(listedUrlBrand);
  }, [listedUrlBrand]);
  const shellBrand = React.useMemo(
    () => ({ brand: current, loading: brandsLoading }),
    [current, brandsLoading],
  );

  const chooseBrand = (brandId: string) => {
    setPickedId(brandId);
    // On a brand route, stay in the same section for the new brand.
    if (urlBrand) router.push(`${basePath}/brands/${brandId}${urlBrand[2] ?? ""}`);
  };

  const link = (d: Destination) => ({
    href: hrefFor(d.key, basePath, current?.id),
    "aria-current": d.key === active ? ("page" as const) : undefined,
  });

  return (
    <TooltipProvider>
      <Toaster>
        <a
          href="#main"
          onClick={() => document.getElementById("main")?.focus()}
          className={cn(
            buttonVariants(),
            "sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50",
          )}
        >
          Skip to content
        </a>
        <div className="flex min-h-dvh flex-col">
          <header className="sticky top-0 z-40 flex h-14 items-center gap-2 border-b bg-background px-4 supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl lg:px-6">
            <Link
              href={basePath || "/"}
              className="hidden h-11 items-center rounded-full px-2 font-display text-body font-semibold lg:inline-flex"
            >
              AutoMarketer
            </Link>
            {current && (
              <BrandSwitcher
                workspaces={workspaces}
                brands={brands}
                current={current}
                onChoose={chooseBrand}
              />
            )}
            {/* On phones the brand switcher fills the row; without it the spacer does. */}
            <div className={current ? "hidden flex-1 lg:block" : "flex-1"} />
            <ThemeMenu />
            <AccountMenu user={user} basePath={basePath} onSignOut={onSignOut} />
          </header>
          <div className="flex flex-1">
            <nav
              aria-label="Main"
              data-slot="sidebar-nav"
              className="sticky top-14 hidden h-[calc(100dvh-56px)] w-[88px] shrink-0 flex-col items-center gap-1 border-r bg-sidebar py-4 text-sidebar-foreground lg:flex"
            >
              {destinations.map((d) => (
                <React.Fragment key={d.key}>
                  {d.key === "settings" && <div className="flex-1" />}
                  <Link
                    {...link(d)}
                    className="group flex w-[72px] flex-col items-center gap-1 rounded-lg py-2 text-[11px] leading-none font-medium text-muted-foreground transition-colors duration-(--duration-fast) ease-standard hover:bg-accent hover:text-foreground aria-[current=page]:font-semibold aria-[current=page]:text-sidebar-accent-foreground"
                  >
                    <span className="grid size-10 place-items-center rounded-[12px] group-aria-[current=page]:bg-sidebar-accent">
                      <d.Icon className="size-5" aria-hidden />
                    </span>
                    {d.label}
                  </Link>
                </React.Fragment>
              ))}
            </nav>
            <main
              id="main"
              tabIndex={-1}
              // --bottom-bar: what is fixed at the bottom (the tab bar), so floating controls clear it.
              className="min-w-0 flex-1 px-4 pt-6 pb-[calc(80px+env(safe-area-inset-bottom))] [--bottom-bar:calc(56px+env(safe-area-inset-bottom))] focus:outline-none lg:p-8 lg:[--bottom-bar:0px]"
            >
              <div className="max-w-6xl">
                <ShellBrandContext.Provider value={shellBrand}>
                  {children}
                </ShellBrandContext.Provider>
              </div>
            </main>
          </div>
        </div>
        <nav
          aria-label="Main"
          data-slot="tab-bar"
          className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t bg-background pb-[env(safe-area-inset-bottom)] supports-[backdrop-filter]:bg-background/80 supports-[backdrop-filter]:backdrop-blur-xl lg:hidden"
        >
          {destinations
            .filter((d) => tabBarKeys.includes(d.key))
            .map((d) => (
              <Link key={d.key} {...link(d)} className={tabItem}>
                <d.Icon className="size-6" aria-hidden />
                {d.label}
              </Link>
            ))}
          <Sheet open={moreOpen} onOpenChange={setMoreOpen}>
            <SheetTrigger
              className={cn(tabItem, active && moreKeys.includes(active) && "text-link")}
            >
              <Ellipsis className="size-6" aria-hidden />
              More
            </SheetTrigger>
            <SheetContent side="bottom" aria-describedby={undefined}>
              <SheetHeader>
                <SheetTitle>More</SheetTitle>
              </SheetHeader>
              <div className="flex flex-col gap-1">
                {destinations
                  .filter((d) => moreKeys.includes(d.key))
                  .map((d) => (
                    <Link
                      key={d.key}
                      {...link(d)}
                      onClick={() => setMoreOpen(false)}
                      className="flex h-12 items-center gap-3 rounded-md px-3 text-body aria-[current=page]:bg-accent"
                    >
                      <d.Icon className="size-5 text-muted-foreground" aria-hidden />
                      {d.label}
                    </Link>
                  ))}
              </div>
            </SheetContent>
          </Sheet>
        </nav>
      </Toaster>
    </TooltipProvider>
  );
}
