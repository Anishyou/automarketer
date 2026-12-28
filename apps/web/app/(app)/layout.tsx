"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AppShell } from "@/components/shell/app-shell";
import { DeletionBanner } from "@/components/settings/data-settings";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { useBrands } from "@/lib/api/brands";
import { api, isUnauthenticated } from "@/lib/api/client";
import { meQuery } from "@/lib/api/me";

const TIMEZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

type Show = ReturnType<typeof useToast>["show"];

// The shell mounts the Toaster, so the sign-out toast is raised through a child inside it.
function ToastHandle({ to }: { to: React.RefObject<Show | null> }) {
  const { show } = useToast();
  React.useEffect(() => {
    to.current = show;
  }, [show, to]);
  return null;
}

// Every app route needs a session: GET /v1/me feeds the shell. A 401 sends the user to sign in
// (the query client in app/providers.tsx does that for every query).
export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const toast = React.useRef<Show | null>(null);
  const me = useQuery(meQuery);
  // The switcher's brands; it stays hidden until they load. Brands still setting up have no sections.
  const brands = useBrands(me.data?.memberships.map((m) => m.workspace_id));
  const shellBrands = (brands.data ?? []).filter((b) => !b.settingUp);
  // A brand route whose brand is not listed (just created, or still setting up) hides the switcher
  // rather than naming another brand current.
  const urlBrand = pathname.match(/^\/brands\/([^/]+)/)?.[1];
  const shown = urlBrand && !shellBrands.some((b) => b.id === urlBrand) ? [] : shellBrands;

  const signOut = async () => {
    try {
      const { response } = await api.POST("/v1/auth/logout");
      // 401: the session had already ended, which is what signing out wants.
      if (response.status === 204 || response.status === 401) {
        queryClient.clear();
        router.replace("/auth");
        return;
      }
    } catch {
      // A network failure: fall through to the toast.
    }
    toast.current?.({
      variant: "error",
      title: "Couldn't sign you out",
      description: "Check your connection and try again.",
    });
  };

  // FR-L5: on every page, because the settings pages reach a workspace only through its brands.
  const cancelDeletion = async (workspaceId: string) => {
    try {
      const { response } = await api.DELETE("/v1/workspaces/{workspace_id}/deletion", {
        params: { path: { workspace_id: workspaceId } },
      });
      if (response.status === 204) {
        await queryClient.invalidateQueries();
        toast.current?.({ title: "Deletion cancelled", variant: "success" });
        return;
      }
    } catch {}
    toast.current?.({
      variant: "error",
      title: "Couldn't cancel the deletion",
      description: "Check your connection and try again.",
    });
  };

  // A failed refetch keeps the page: it may hold what can't be shown again, like a new API key.
  if (me.isError && !me.data && !isUnauthenticated(me.error)) {
    return (
      <main className="mx-auto max-w-2xl px-4 py-16">
        <Banner
          variant="danger"
          title="Couldn't load your account"
          description="Check your connection and try again."
          action={
            <Button variant="secondary" size="sm" onClick={() => me.refetch()}>
              Try again
            </Button>
          }
        />
      </main>
    );
  }
  if (!me.data) {
    return (
      <div aria-busy="true" className="min-h-dvh">
        <span className="sr-only">Loading</span>
      </div>
    );
  }

  const { email, memberships } = me.data;
  return (
    <AppShell
      user={{ email, role: memberships[0]?.role ?? "viewer" }}
      workspaces={memberships.map((m) => ({ id: m.workspace_id, name: m.workspace_name }))}
      brands={shown.map((b) => ({
        id: b.id,
        workspaceId: b.workspaceId,
        name: b.name,
        vertical: b.vertical,
        logo: null,
        colour: b.colour,
      }))}
      brandsLoading={brands.isPending}
      basePath=""
      onSignOut={signOut}
    >
      <ToastHandle to={toast} />
      {memberships.map(
        (m) =>
          m.delete_after && (
            <div key={m.workspace_id} className="mb-6">
              <DeletionBanner
                workspaceName={m.workspace_name}
                deleteAfter={m.delete_after}
                timezone={TIMEZONE}
                onCancel={() => cancelDeletion(m.workspace_id)}
              />
            </div>
          ),
      )}
      {children}
    </AppShell>
  );
}
