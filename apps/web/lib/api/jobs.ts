import { queryOptions, useQuery, type QueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./client";

const POLL_MS = 1000;
export const FINISHED = ["succeeded", "dead", "cancelled"];

// GET /v1/jobs/{job_id}. A state younger than one poll is fresh, so a prefetched job does not
// load twice when the screen that polls it mounts.
export const jobQuery = (jobId: string) =>
  queryOptions({
    queryKey: ["job", jobId],
    staleTime: POLL_MS,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/jobs/{job_id}", {
        params: { path: { job_id: jobId } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

// A job's live state (FR-K2), polled every second until it finishes or is gone (404). There
// is no event stream yet, so polling is the live progress.
export function useJob(jobId: string | null) {
  return useQuery({
    ...jobQuery(jobId ?? ""),
    enabled: jobId !== null,
    refetchInterval: (query) =>
      FINISHED.includes(query.state.data?.status ?? "") ||
      (query.state.error instanceof ApiError && query.state.error.status === 404)
        ? false
        : POLL_MS,
  });
}

const GIVE_UP_MS = 10 * 60 * 1000;

// The result of a job once it succeeded, else null (also when it gets no turn in ten minutes). A
// read that fails is tried again: the job goes on without this page.
export async function waitForJob(queryClient: QueryClient, jobId: string) {
  const until = Date.now() + GIVE_UP_MS;
  for (let misses = 0; misses < 5 && Date.now() < until;) {
    try {
      const job = await queryClient.fetchQuery({ ...jobQuery(jobId), staleTime: 0 });
      if (FINISHED.includes(job.status)) return job.status === "succeeded" ? job.result : null;
      misses = 0;
    } catch {
      misses += 1;
    }
    await new Promise((r) => setTimeout(r, POLL_MS));
  }
  return null;
}
