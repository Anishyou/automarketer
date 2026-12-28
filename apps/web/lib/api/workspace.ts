import { queryOptions } from "@tanstack/react-query";
import { api, ApiError } from "./client";
import type { components } from "./schema";

// The workspace's settings, shared by the calendar's auto-write switch and the onboarding wizard.
export const workspaceQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["workspace", workspaceId],
    enabled: Boolean(workspaceId),
    retry: false, // what depends on it is left out when its read fails
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

type Route = components["schemas"]["RouteOut"];
type Choices = components["schemas"]["ChoicesOut"];

// The AI models the workspace can choose from (FR-E7).
export const providersQuery = (workspaceId: string | undefined) =>
  queryOptions({
    queryKey: ["workspace-providers", workspaceId],
    enabled: Boolean(workspaceId),
    retry: false, // without them the choice is left out
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/workspaces/{workspace_id}/providers", {
        params: { path: { workspace_id: workspaceId! } },
      });
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

const STANDARD = "standard"; // the instance's own choice
const NAMES: Record<string, string> = {
  openai: "OpenAI",
  anthropic: "Anthropic",
  stability: "Stability AI",
};
const label = (r: Route) => `${r.model} (${NAMES[r.provider] ?? r.provider})`;

export const modelValue = (route: Route | null | undefined) =>
  route ? `${route.provider}/${route.model}` : STANDARD;

export const toRoute = (value: string): Route | null => {
  if (value === STANDARD) return null;
  const [provider, ...model] = value.split("/");
  return { provider, model: model.join("/") };
};

// The standard one, then every model; a chosen one that is no longer offered stays readable.
export const modelOptions = (choices: Choices | undefined, chosen: Route | null | undefined) => {
  if (!choices) return [];
  const options = choices.options.map((r) => ({ value: modelValue(r), label: label(r) }));
  const gone = chosen && !options.some((o) => o.value === modelValue(chosen));
  if (options.length < 2 && !gone) return [];
  return [
    { value: STANDARD, label: `Standard: ${label(choices.default)}` },
    ...options,
    ...(gone
      ? [{ value: modelValue(chosen), label: `${label(chosen)}, not available: Standard is used` }]
      : []),
  ];
};
