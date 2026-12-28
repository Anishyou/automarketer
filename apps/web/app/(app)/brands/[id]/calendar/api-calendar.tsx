"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { formatInTimeZone } from "date-fns-tz";
import type { Refusal, SlotEditing } from "@/components/brand/add-post-sheet";
import { addDays, CalendarScreen, type CalendarItem } from "@/components/brand/calendar-screen";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, isUnauthenticated } from "@/lib/api/client";
import { jobQuery, useJob } from "@/lib/api/jobs";
import { answer } from "@/lib/api/post-detail";
import type { components } from "@/lib/api/schema";
import { strategyQuery, toApi, toSlot, toStrategy, useBrandHeader } from "@/lib/api/strategy";
import { workspaceQuery } from "@/lib/api/workspace";

type Out = components["schemas"]["CalendarOut"];
type SlotOut = components["schemas"]["SlotOut"];
type Written = components["schemas"]["WritePostsOut"];
type Range = { from: string; to: string };

const FINISHED = ["succeeded", "dead", "cancelled"];
const PLANNED_DAYS = 92; // the API's longest range
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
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

// FR-D4: the one toast for a move the API refused, by status and code.
function moveError(status: number, code: string | undefined) {
  const [title, description] =
    status === 409 && code === "slot_has_post"
      ? ["This post is written or being written", "Change its time in Review."]
      : status === 409 && code === "slot_too_close"
        ? ["Too close to another post", "Posts on one platform need at least 2 hours between them."]
        : status === 409 && code === "slot_started"
          ? ["This post's time has passed", "Only upcoming posts can move."]
          : status === 422
            ? ["Pick a later day", "Posts can move to a day from now to a year ahead."]
            : status === 404
              ? ["This post isn't on the calendar any more", "We loaded the calendar again."]
              : status === 403
                ? ["You can't move posts for this brand", "Ask someone who can edit it."]
                : ["Couldn't move the post", "Check your connection and try again."];
  return { variant: "error" as const, title, description };
}

const COULD_NOT_SWITCH = {
  variant: "error" as const,
  title: "Couldn't change automatic writing",
  description: "Check your connection and try again.",
};

// The calendar on the API (FR-D4, FR-H7): the planned slots as text cards (written posts appear
// in Review, not on the cards), in the brand's zone from GET …/calendar, and generation followed
// through its job. A future slot without a post moves by drag or the Sheet (PATCH
// /v1/calendar-slots/{id}): the card moves at once and goes back if the API refuses. Someone who
// may edit also adds and removes slots and asks for new ideas (followed through their job), shown
// once the API has answered. Write posts
// queues the posts for every open slot; the Switch row is the workspace's auto_write (FR-E1) for
// the first membership.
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
  // Everything planned from today, for the caption and the empty state: as far ahead as the API
  // lists in one read, so a post added months ahead still counts.
  const today = tz && formatInTimeZone(Date.now(), tz, "yyyy-MM-dd");
  const planned = useQuery({
    queryKey: ["calendar", brandId, "planned", today],
    enabled: Boolean(today),
    retry: false,
    queryFn: () => get({ from: today!, to: addDays(today!, PLANNED_DAYS) }),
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
  const [genWeeks, setGenWeeks] = React.useState(4); // what the job plans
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
        title: `Next ${genWeeks} weeks planned`,
        description: `${result?.slots ?? 0} posts planned. Nothing is posted until you approve it.`,
      });
  }, [genJob, genWeeks, status, result, queryClient, brandId, toast]);

  const generate = async () => {
    try {
      const { data, error, response } = await api.POST("/v1/brands/{brand_id}/calendar/generate", {
        params: { path: { brand_id: brandId } },
        body: {},
      });
      if (data) {
        setGenWeeks(data.weeks);
        return setGenJob(data.job_id);
      }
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
  const workspace = useQuery(workspaceQuery(workspaceId));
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

  // Per slot: the latest move's number, the moves in flight and the last starts_at the API
  // confirmed, so only the latest answer acts and a refused move goes back there.
  const moves = React.useRef(
    new Map<string, { latest: number; inFlight: number; confirmed: string }>(),
  );
  const calendarKey = ["calendar", brandId];
  const writeSlot = (id: string, change: (s: SlotOut) => SlotOut | null) =>
    queryClient.setQueriesData<Out>({ queryKey: calendarKey }, (out) =>
      out?.slots.some((s) => s.id === id)
        ? {
            ...out,
            slots: out.slots.flatMap((s) => (s.id === id ? (change(s) ?? []) : [s])),
          }
        : out,
    );
  const moveSlot = async (id: string, at: string): Promise<boolean> => {
    let m = moves.current.get(id);
    if (!m) moves.current.set(id, (m = { latest: 0, inFlight: 0, confirmed: "" }));
    if (m.inFlight === 0) {
      const cached = queryClient
        .getQueriesData<Out>({ queryKey: calendarKey })
        .flatMap(([, out]) => out?.slots ?? [])
        .find((s) => s.id === id);
      m.confirmed = cached?.starts_at ?? at;
    }
    const n = ++m.latest;
    m.inFlight += 1;
    try {
      // A refetch that read the old time must not land after the move.
      await queryClient.cancelQueries({ queryKey: calendarKey });
      writeSlot(id, (s) => ({ ...s, starts_at: at }));
      let status = 0;
      let code: string | undefined;
      try {
        const { data, error, response } = await api.PATCH("/v1/calendar-slots/{calendar_slot_id}", {
          params: { path: { calendar_slot_id: id } },
          // regenerate_idea defaults to false; the generated type marks defaults as required.
          body: { starts_at: at } as components["schemas"]["SlotEditIn"],
        });
        if (data) {
          m.confirmed = data.slot.starts_at;
          // Moving a slot whose new idea is being written asks for it again, for the new day.
          if (data.job_id && n >= (ideaJobs.current.get(id)?.move ?? 0))
            ideaJobs.current.set(id, { job: data.job_id, move: n });
          if (n !== m.latest) return false; // a newer move of this slot decides
          await queryClient.cancelQueries({ queryKey: calendarKey });
          writeSlot(id, () => data.slot);
          return true;
        }
        status = response.status;
        code = new ApiError(status, error).code;
      } catch {}
      if (n !== m.latest) return false;
      const back = m.confirmed;
      writeSlot(id, (s) => (status === 404 ? null : { ...s, starts_at: back }));
      toast(moveError(status, code));
      return false;
    } finally {
      m.inFlight -= 1;
      void reread();
    }
  };
  const moving = () => [...moves.current.values()].some((x) => x.inFlight > 0);
  // A refetch while any slot's move is in flight could read that slot's old time; the last move
  // to end reads the calendar again.
  const reread = async (throwOnError = false) => {
    if (!moving()) await queryClient.invalidateQueries({ queryKey: calendarKey }, { throwOnError });
  };

  const strategy = useQuery({
    ...strategyQuery(brandId),
    // No Try again here: a read that failed for good would hide Add post.
    retry: (failures, error) => !isUnauthenticated(error) && failures < 3,
  });
  const saved = React.useMemo(
    () => (strategy.data?.saved_at ? toStrategy(strategy.data) : null),
    [strategy.data],
  );
  // A slot that has gone: out of every cached range, and its moves still in flight say nothing.
  const drop = async (id: string) => {
    const m = moves.current.get(id);
    if (m) m.latest += 1;
    await queryClient.cancelQueries({ queryKey: calendarKey });
    writeSlot(id, () => null);
  };
  // After a refusal the screen shows what the API has now.
  const refused = async (refusal: Refusal, id?: string) => {
    if (id && refusal.code === "calendar_slot_not_found") await drop(id);
    void reread();
    void queryClient.invalidateQueries({ queryKey: ["strategy", brandId] });
    return refusal;
  };
  const addSlot: SlotEditing["onAdd"] = async ({ at, platform, format, ...slot }) => {
    const added = await answer(
      api.POST("/v1/brands/{brand_id}/calendar/slots", {
        params: { path: { brand_id: brandId } },
        body: {
          ...slot,
          starts_at: at,
          platform: toApi(platform),
          format: format.toLowerCase() as SlotOut["format"],
        },
      }),
    );
    if (!added.ok) return refused(added);
    // Into every loaded range that holds its day; the others load it.
    await queryClient.cancelQueries({ queryKey: calendarKey });
    const day = formatInTimeZone(added.value.starts_at, tz!, "yyyy-MM-dd");
    for (const [key, out] of queryClient.getQueriesData<Out>({ queryKey: calendarKey })) {
      const [from, to] =
        key[2] === "planned" ? [today!, addDays(today!, PLANNED_DAYS)] : key.slice(2);
      if (out && (from as string) <= day && day < (to as string))
        queryClient.setQueryData<Out>(key, {
          ...out,
          // A refetch may have read it before the POST answered.
          slots: [...out.slots.filter((s) => s.id !== added.value.id), added.value],
        });
    }
    void reread();
    return { ok: true, value: added.value.id };
  };
  const removeSlot: SlotEditing["onRemove"] = async (id) => {
    const removed = await answer(
      api
        .DELETE("/v1/calendar-slots/{calendar_slot_id}", {
          params: { path: { calendar_slot_id: id } },
        })
        // A 204 has no data.
        .then((r) => ({ ...r, data: r.response.ok || undefined })),
    );
    if (!removed.ok) return refused(removed, id);
    await drop(id);
    void reread();
    return { ok: true, value: null };
  };

  // The job writing each slot's new idea, with the number of the move that asked for it, if one did.
  const ideaJobs = React.useRef(new Map<string, { job: string; move: number }>());
  const mounted = React.useRef(true);
  React.useEffect(() => {
    mounted.current = true;
    return () => void (mounted.current = false);
  }, []);
  const newIdea: SlotEditing["onNewIdea"] = async (id) => {
    ideaJobs.current.delete(id);
    const move = moves.current.get(id)?.latest ?? 0;
    const asked = await answer(
      api.PATCH("/v1/calendar-slots/{calendar_slot_id}", {
        params: { path: { calendar_slot_id: id } },
        body: { regenerate_idea: true },
      }),
    );
    if (!asked.ok) return refused(asked, id);
    // A move that replaced this job may have answered first; its job is the one to follow.
    if (!ideaJobs.current.has(id)) ideaJobs.current.set(id, { job: asked.value.job_id!, move });
    const outcome = await ideaOutcome(id);
    ideaJobs.current.delete(id);
    // The new idea (or why there is none) is on the calendar before this answers.
    for (let tries = 0; tries < 3; tries++) {
      while (moving()) await wait(100);
      try {
        await reread(true);
        break;
      } catch {
        await wait(1000);
      }
    }
    return outcome === "regenerated"
      ? { ok: true, value: null }
      : { ok: false, status: 0, code: outcome === "skipped" ? "skipped" : "failed" };
  };
  // Follows the slot's job until it ends, or the one a move replaced it with.
  const ideaOutcome = async (id: string): Promise<string | undefined> => {
    for (; ; await wait(1000)) {
      // Off the calendar nobody hears the answer, so it never comes.
      if (!mounted.current) return new Promise(() => {});
      const asked = ideaJobs.current.get(id)!;
      try {
        const job = await queryClient.fetchQuery({ ...jobQuery(asked.job), staleTime: 0 });
        if (!FINISHED.includes(job.status)) continue;
        if (moves.current.get(id)?.inFlight || ideaJobs.current.get(id) !== asked) continue;
        return job.status === "succeeded"
          ? (job.result as { outcome?: string } | null)?.outcome
          : undefined;
      } catch (e) {
        // The job is gone or not ours; anything else is tried again.
        if (e instanceof ApiError && e.status < 500) return undefined;
      }
    }
  };

  const items = (out: Out | undefined): CalendarItem[] =>
    (out?.slots ?? []).map((s) => ({ kind: "slot", id: s.id, ...toSlot(s, brandId) }));
  const progress = job.data?.progress ?? 0;
  const canEdit = member?.role === "owner" || member?.role === "admin" || member?.role === "editor";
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
              title: `Planning the next ${genWeeks} weeks`,
              count: `${progress} %`,
              value: progress,
              label: "Planning posts",
            }
          : null
      }
      onGenerate={generate}
      weeks={planned.data?.default_weeks}
      onWritePosts={writePosts}
      onMove={moveSlot}
      canMove={canEdit}
      slotEditing={
        canEdit
          ? { strategy: saved, onAdd: addSlot, onRemove: removeSlot, onNewIdea: newIdea }
          : undefined
      }
      writing={writing}
      autoWrite={
        member && workspace.data
          ? {
              on: autoOn ?? workspace.data.auto_write,
              heldUntil: planned.data?.drafts_held_until ?? null,
              canChange: member.role === "owner" || member.role === "admin",
              onChange: (on) => void switchAutoWrite(on),
            }
          : undefined
      }
    />
  );
}
