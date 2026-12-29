"use client";

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LearningsScreen } from "@/components/insights/learnings-screen";
import type { BrandLearnings } from "@/components/insights/types";
import { useToast } from "@/components/ui/toast";
import { api } from "@/lib/api/client";
import { learningsQuery } from "@/lib/api/learnings";
import { useMembership } from "@/lib/api/me";
import { useBrandHeader } from "@/lib/api/strategy";

const RETRY = "Check your connection and try again.";
const envelope = (error: unknown) =>
  (error as { error?: { code?: string; message?: string } } | undefined)?.error;

// The brand's learnings on the API (FR-I5): read by everyone, changed by whoever may edit.
export function ApiLearnings({ brandId }: { brandId: string }) {
  const { show: toast } = useToast();
  const queryClient = useQueryClient();
  const brand = useBrandHeader(brandId);
  const role = useMembership(brandId)?.role;
  const query = learningsQuery(brandId);
  const list = useQuery(query);

  const apply = async (next: (l: BrandLearnings) => BrandLearnings) => {
    await queryClient.cancelQueries({ queryKey: query.queryKey });
    queryClient.setQueryData(
      query.queryKey,
      (old) => old && { ...old, learnings: next(old.learnings) },
    );
    void queryClient.invalidateQueries({ queryKey: query.queryKey });
  };
  const without = (id: string) => (l: BrandLearnings) => ({
    ...l,
    current: l.current.filter((x) => x.id !== id),
  });
  const refuse = async (id: string, title: string, error: unknown) => {
    const problem = envelope(error);
    // The weekly update or a teammate ended it meanwhile.
    const gone = problem?.code === "learning_not_found";
    toast({
      variant: "error",
      title,
      description: gone
        ? "It was replaced or removed meanwhile."
        : problem?.code === "learnings_too_long" && problem.message
          ? problem.message
          : problem?.code === "validation_error"
            ? "Use plain text without special characters."
            : RETRY,
    });
    if (gone) await apply(without(id));
    return false;
  };

  return (
    <LearningsScreen
      basePath=""
      brand={brand}
      timezone={list.data?.timezone ?? "UTC"}
      data={list.data?.learnings ?? null}
      canEdit={role !== undefined && role !== "viewer"}
      onChange={async (id, patch) => {
        const title = "Couldn't save the learning";
        try {
          const { data, error } = await api.PATCH("/v1/learnings/{learning_id}", {
            params: { path: { learning_id: id } },
            body: patch,
          });
          if (!data) return await refuse(id, title, error);
          await apply((l) => ({
            ...l,
            current: l.current.map((x) =>
              x.id === id ? { ...x, text: data.text, pinned: data.pinned } : x,
            ),
          }));
          return true;
        } catch {
          return refuse(id, title, undefined);
        }
      }}
      onRemove={async (id) => {
        const title = "Couldn't remove the learning";
        try {
          const { error, response } = await api.DELETE("/v1/learnings/{learning_id}", {
            params: { path: { learning_id: id } },
          });
          if (!response.ok) return await refuse(id, title, error);
          await apply((l) => {
            const gone = l.current.find((x) => x.id === id);
            const ended = gone && {
              ...gone,
              from: gone.since,
              to: new Date().toISOString(),
              why: "Removed.",
            };
            return { ...without(id)(l), history: ended ? [ended, ...l.history] : l.history };
          });
          return true;
        } catch {
          return refuse(id, title, undefined);
        }
      }}
      onReload={
        list.isError && !list.data ? async () => !(await list.refetch()).isError : undefined
      }
    />
  );
}
