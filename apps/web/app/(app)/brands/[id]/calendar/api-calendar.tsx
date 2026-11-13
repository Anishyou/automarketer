"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { formatInTimeZone } from "date-fns-tz";
import { addDays, CalendarScreen, type CalendarItem } from "@/components/brand/calendar-screen";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import { useJob } from "@/lib/api/jobs";
import type { components } from "@/lib/api/schema";
import { NEXT_4_WEEKS, toSlot, useBrandHeader } from "@/lib/api/strategy";

type Out = components["schemas"]["CalendarOut"];
type Written = components["schemas"]["WritePostsOut"];
type Range = { from: string; to: string };

const FINISHED = ["succeeded", "dead", "cancelled"];
const COULD_NOT_PLAN = {
  variant: "error" as const,
  title: "Couldn't plan the calendar",
  description: "Try again, or come back later.",
};

const COULD_NOT_WRITE = {
  variant: "error" as const,
  title: "Couldn't write posts",
  description: "Check your connection and try again.",
};
const IN_REVIEW = "They appear in Review when they're ready.";
const posts = (n: number) => (n === 1 ? "1 post" : `${n} posts`);

// FR-D4: the one toast for a Write posts answer.
function writtenToast({ queued, over_limit }: Written) {
  if (queued > 0)
    return {
      variant: "success" as const,
      title: `Writing ${posts(queued)}`,
      description:
        over_limit > 0
          ? `${over_limit} more ${over_limit === 1 ? "post waits" : "posts wait"} for the next daily limit. Use Write posts again after it resets.`
          : `${IN_REVIEW} Nothing is posted until you approve it.`,
    };
  if (over_limit > 0)
    return {
      variant: "error" as const,
      title: "Today's limit for new posts is reached",
      description: "Use Write posts again after the daily limit resets.",
    };
  return { title: "All planned posts are written or being written", description: IN_REVIEW };
}

const COULD_NOT_SWITCH = {
  variant: "error" as const,
  title: "Couldn't change automatic writing",
  description: "Check your connection and try again.",
};

// The calendar on the API (FR-D4, FR-H7): the planned slots as text cards (written posts appear
// in Review, not on the cards), in the brand's zone from GET …/calendar, and generation followed
// through its job. No slot API exists, so nothing moves. Write posts queues the posts for every
// open slot; the Switch row is the workspace's auto_write (FR-E1) for the first membership.
export function ApiCalendar({ brandId }: { brandId: string }) {
  const router = useRouter();
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const brand = useBrandHeader(brandId);
  const get = async (query?: Range) => {
    const { data, error, response } = await api.GET("/v1/brands/{brand_id}/calendar", {
      params: { path: { brand_id: brandId }, query },
    });
    if (!data) throw new ApiError(response.status, error);
    return data;
  };
  // Without a range: the brand's zone (the only API that gives it).
  const summary = useQuery({
    queryKey: ["calendar", brandId],
    retry: false, // the error Banner's Try again is the retry
    queryFn: () => get(),
  });
  const tz = summary.data?.timezone;
  // Everything planned from today, for the caption: through today + 28, the last day a
  // generation (tomorrow + 4 weeks) plans.
  const today = tz && formatInTimeZone(Date.now(), tz, "yyyy-MM-dd");
  const planned = useQuery({
    queryKey: ["calendar", brandId, "planned", today],
    enabled: Boolean(today),
    retry: false,
    queryFn: () => get({ from: today!, to: addDays(today!, 29) }),
  });
  const [range, setRange] = React.useState<Range | null>(null);
  const onRange = React.useCallback((from: string, to: string) => setRange({ from, to }), []);
  const grid = useQuery({
    queryKey: ["calendar", brandId, range?.from, range?.to],
    enabled: range !== null,
    retry: false,
    queryFn: () => get(range!),
  });

  const [genJob, setGenJob] = React.useState<string | null>(null);
  const job = useJob(genJob);
  const status = job.data?.status;
  const result = job.data?.result as { outcome?: string; slots?: number } | null | undefined;
  React.useEffect(() => {
    if (!genJob || !status || !FINISHED.includes(status)) return;
    setGenJob(null);
    if (status !== "succeeded") return toast(COULD_NOT_PLAN);
    void queryClient.invalidateQueries({ queryKey: ["calendar", brandId] });
    if (result?.outcome === "skipped")
      toast({
        title: "Your strategy changed while we planned",
        description: "Generate again to plan with the new one.",
      });
    else
      toast({
        variant: "success",
        title: "Next 4 weeks planned",
        description: `${result?.slots ?? 0} posts planned. Nothing is posted until you approve it.`,
      });
  }, [genJob, status, result, queryClient, brandId, toast]);

  const generate = async () => {
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/calendar/generate", {
        params: { path: { brand_id: brandId } },
        body: NEXT_4_WEEKS,
      });
      if (data) return setGenJob(data.job_id);
      if (new ApiError(response.status, error).code === "strategy_not_saved")
        return toast({
          variant: "error",
          title: "Save your strategy first",
          description: "We plan the calendar from your saved strategy.",
          action: {
            label: "Go to strategy",
            altText: "Go to strategy",
            onClick: () => router.push(`/brands/${brandId}/strategy`),
          },
        });
    } catch {}
    toast(COULD_NOT_PLAN);
  };

  const [writing, setWriting] = React.useState(false);
  const writePosts = async () => {
    setWriting(true);
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/posts/generate", {
        params: { path: { brand_id: brandId } },
      });
      if (data) return toast(writtenToast(data));
      if (response.status === 403)
        return toast({
          variant: "error",
          title: "You can't write posts for this brand",
          description: "Ask someone who can edit it.",
        });
      if (new ApiError(response.status, error).code === "strategy_not_saved")
        return toast({
          variant: "error",
          title: "Save your strategy first",
          description: "We write posts from your saved strategy.",
          action: {
            label: "Go to strategy",
            altText: "Go to strategy",
            onClick: () => router.push(`/brands/${brandId}/strategy`),
          },
        });
      toast(COULD_NOT_WRITE);
    } catch {
      toast(COULD_NOT_WRITE);
    } finally {
      setWriting(false);
    }
  };

  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/me");
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  const member = me.data?.memberships[0];
  const workspaceId = member?.workspace_id;
  const workspace = useQuery({
    queryKey: ["workspace", workspaceId],
    enabled: Boolean(workspaceId),
    retry: false, // the switch is left out when its read fails
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });
  // The value shown while a change is saved; null shows the saved value.
  const [autoOn, setAutoOn] = React.useState<boolean | null>(null);
  const switching = React.useRef(false);
  const switchAutoWrite = async (on: boolean) => {
    if (switching.current || !workspaceId) return; // changes made while one is saved are ignored
    switching.current = true;
    setAutoOn(on);
    // A refetch that read the row before this change must not land after it.
    const stale = () => queryClient.cancelQueries({ queryKey: ["workspace", workspaceId] });
    await stale();
    try {
      const { data, response } = await api.PATCH("/v1/workspaces/{workspace_id}", {
        params: { path: { workspace_id: workspaceId } },
        body: { auto_write: on },
      });
      if (data) {
        await stale();
        queryClient.setQueryData(["workspace", workspaceId], data);
        toast(
          data.auto_write
            ? {
                variant: "success",
                title: "Automatic writing is on",
                description: "We write each post 8 days before it goes out.",
              }
            : {
                title: "Automatic writing is off",
                description:
                  "We won't write posts until you use Write posts or turn this on again.",
              },
        );
      } else if (response.status === 403)
        toast({
          variant: "error",
          title: "You can't change this setting",
          description: "Ask an owner or admin to change this.",
        });
      else toast(COULD_NOT_SWITCH);
    } catch {
      toast(COULD_NOT_SWITCH);
    } finally {
      switching.current = false;
      setAutoOn(null);
    }
  };

  const items = (out: Out | undefined): CalendarItem[] =>
    (out?.slots ?? []).map((s) => ({ kind: "slot", id: s.id, ...toSlot(s, brandId) }));
  const progress = job.data?.progress ?? 0;
  return (
    <CalendarScreen
      // Mounted again once the zone is known, so today and the first range are the brand's.
      key={tz ?? ""}
      brand={brand}
      basePath=""
      timezone={tz ?? "UTC"}
      now={new Date().toISOString()}
      // Month on a desktop; a phone's month cells are too small for text cards, so Week there.
      defaultView={
        typeof window !== "undefined" && window.matchMedia("(min-width: 1024px)").matches
          ? "month"
          : "week"
      }
      items={items(grid.data)}
      planned={items(planned.data)}
      load={planned.data ? "ready" : summary.isError || planned.isError ? "error" : "loading"}
      gridLoad={grid.data ? "ready" : grid.isError ? "error" : "loading"}
      onRetry={() =>
        void (!tz ? summary.refetch() : !planned.data ? planned.refetch() : grid.refetch())
      }
      onRange={tz ? onRange : undefined}
      generating={
        genJob
          ? {
              title: "Planning the next 4 weeks",
              count: `${progress} %`,
              value: progress,
              label: "Planning posts",
            }
          : null
      }
      onGenerate={generate}
      onWritePosts={writePosts}
      writing={writing}
      autoWrite={
        member && workspace.data
          ? {
              on: autoOn ?? workspace.data.auto_write,
              canChange: member.role === "owner" || member.role === "admin",
              onChange: (on) => void switchAutoWrite(on),
            }
          : undefined
      }
    />
  );
}
