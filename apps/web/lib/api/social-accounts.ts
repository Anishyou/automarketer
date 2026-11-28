import * as React from "react";
import { queryOptions, useQueryClient } from "@tanstack/react-query";
import type { ToastOptions } from "@/components/ui/toast";
import { api, ApiError } from "./client";
import { isSafeUrl } from "./post-detail";
import type { components } from "./schema";

export type SocialAccountsOut = components["schemas"]["SocialAccountsOut"];
export type SyncProblem = { message: string; retry: boolean };
// `stale`: a later sync for the brand started meanwhile, so this answer was not applied.
export type SyncResult = { ok: boolean; data?: SocialAccountsOut; stale?: boolean };

export const PARTNER_PROBLEM = "Couldn't check with our publishing partner";

const messageOf = (error: unknown) =>
  (error as { error?: { message?: string } } | undefined)?.error?.message;

// GET /v1/brands/{brand_id}/social-accounts (FR-H8); no retry below 500, at most 3 otherwise.
export const socialAccountsQuery = (brandId: string | null) =>
  queryOptions({
    queryKey: ["social-accounts", brandId],
    retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 3,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/brands/{brand_id}/social-accounts", {
        params: { path: { brand_id: brandId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

// POST …/sync: writes the answer into the list's cache, or keeps the problem to show (502 or a
// network failure: try again; 409: the API's message; 403: nothing). Only the latest sync
// started is applied; `ok` is false when the problem is worth trying again.
export function useSocialAccountsSync(brandId: string | null) {
  const queryClient = useQueryClient();
  const [problem, setProblem] = React.useState<{ brandId: string; value: SyncProblem } | null>(
    null,
  );
  const latest = React.useRef(0);
  const sync = React.useCallback(async (): Promise<SyncResult> => {
    if (!brandId) return { ok: false };
    const n = ++latest.current;
    const again = { message: "These may be out of date. Try again in a minute.", retry: true };
    let result: SyncResult = { ok: false };
    let next: SyncProblem | null = again;
    try {
      const { data, error, response } = await api.POST(
        "/v1/brands/{brand_id}/social-accounts/sync",
        { params: { path: { brand_id: brandId } } },
      );
      if (data) {
        result = { ok: true, data };
        next = null;
      } else if (response.status === 403) {
        result = { ok: true };
        next = null;
      } else if (response.status === 409) {
        result = { ok: true };
        next = { message: messageOf(error) ?? "", retry: false };
      }
    } catch {}
    if (n !== latest.current) return { ok: false, stale: true };
    if (result.data) {
      const key = socialAccountsQuery(brandId).queryKey;
      await queryClient.cancelQueries({ queryKey: key });
      if (n !== latest.current) return { ok: false, stale: true };
      queryClient.setQueryData(key, result.data);
    }
    setProblem(next && { brandId, value: next });
    return result;
  }, [brandId, queryClient]);
  return { problem: problem?.brandId === brandId ? problem.value : null, sync };
}

// POST …/connect with {"return_to":"settings"}: the partner's URL (http(s) only), or the toast
// to show instead. The caller decides where the URL goes.
export async function connectSocialAccount(
  brandId: string,
): Promise<{ url: string } | { toast: ToastOptions }> {
  let description = "Check your connection and try again.";
  try {
    const { data, error, response } = await api.POST(
      "/v1/brands/{brand_id}/social-accounts/connect",
      { params: { path: { brand_id: brandId } }, body: { return_to: "settings" } },
    );
    if (data && isSafeUrl(data.url)) return { url: data.url };
    const message = messageOf(error);
    if (response.status === 403)
      return {
        toast: {
          variant: "error",
          title: "You can't connect accounts",
          description: "Ask an owner, admin or editor to connect them.",
        },
      };
    if ((response.status === 502 || response.status === 409) && message) description = message;
  } catch {}
  return { toast: { variant: "error", title: "Couldn't connect", description } };
}
