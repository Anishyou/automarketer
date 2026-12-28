"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { format, parseISO } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import { focusHeading, TryAgainBanner } from "@/components/post/post-detail";
import { SettingsHeader } from "@/components/settings/section";
import { UsageSettings } from "@/components/settings/usage-settings";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api/client";
import { useMembership } from "@/lib/api/me";
import { usageQuery } from "@/lib/api/usage";
import { usd } from "@/lib/money";

const LEAD = "What this workspace has used, and its limits.";
const RETRY = "Check your connection and try again.";

// Usage and the monthly budget on the API (FR-L3), for the workspace of the shell's brand.
export function ApiUsage() {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const member = useMembership();
  const query = usageQuery(member?.workspace_id);
  const usage = useQuery(query);

  const save = async (budget: number) => {
    try {
      const { data, response } = await api.PATCH("/v1/workspaces/{workspace_id}", {
        params: { path: { workspace_id: member!.workspace_id } },
        body: { monthly_budget_usd: budget },
      });
      if (data) {
        await queryClient.invalidateQueries({ queryKey: query.queryKey });
        toast({ title: `The monthly budget is ${usd(budget)}`, variant: "success" });
        return null;
      }
      if (response.status === 403) return "Ask an owner or admin to change the budget.";
    } catch {}
    return `Couldn't save the budget. ${RETRY}`;
  };

  const manages = member?.role === "owner" || member?.role === "admin";
  let body: React.ReactNode;
  if (usage.data) {
    const { budget, today } = usage.data;
    body = (
      <UsageSettings
        lead={LEAD}
        groups={[
          {
            label: "Usage this month",
            period: "this month's",
            // Months are UTC, so its first day is the same date for everyone.
            resets: formatInTimeZone(budget.resets_at, "UTC", "d MMM"),
            raise:
              manages && budget.limit_usd < budget.max_usd
                ? "Raise the monthly budget to keep going."
                : undefined,
            meters: [
              {
                id: "budget",
                label: "Spend",
                description: "What this month's writing and images have cost so far",
                used: budget.used_usd,
                limit: budget.limit_usd,
                money: true,
              },
            ],
          },
          {
            label: "Usage today",
            period: "today's",
            resets: format(parseISO(today.resets_at), "HH:mm"),
            meters: [
              {
                id: "posts",
                label: "Posts written",
                description: "New posts and rewrites",
                ...today.posts,
              },
              {
                id: "videos",
                label: "Videos made",
                description: "Short videos for Reels and Stories",
                ...today.renders,
              },
              {
                id: "requests",
                label: "AI requests",
                description: "Every text or image we ask for, checks included",
                ...today.requests,
              },
            ],
          },
        ]}
        budget={
          manages ? { value: budget.limit_usd, max: budget.max_usd, onSave: save } : undefined
        }
      />
    );
  } else if (usage.isError)
    body = (
      <>
        <SettingsHeader title="Usage" lead={LEAD} />
        <TryAgainBanner
          title="Couldn't load the usage"
          description={RETRY}
          onRetry={async () => !(await usage.refetch()).isError}
          onRecovered={() => focusHeading()}
        />
      </>
    );
  else
    body = (
      <>
        <SettingsHeader title="Usage" lead={LEAD} />
        <div aria-busy="true" className="flex flex-col gap-2 rounded-2xl border p-4">
          <span className="sr-only">Loading</span>
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-2 w-full" />
        </div>
      </>
    );
  return <div className="flex max-w-3xl flex-col gap-6">{body}</div>;
}
