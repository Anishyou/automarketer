import createClient from "openapi-fetch";
import type { paths } from "./schema";
import { API_URL } from "./url";

export { API_URL };

// The only way the web app calls the API. The session cookie belongs to the API origin, so every
// request carries credentials; fetch is looked up per call so tests can stub it.
export const api = createClient<paths>({
  baseUrl: API_URL,
  credentials: "include",
  fetch: (request) => globalThis.fetch(request),
});

// A non-2xx answer, with the error envelope's code (`{"error": {"code": …}}`).
export class ApiError extends Error {
  readonly code: string | undefined;

  constructor(
    readonly status: number,
    body: unknown,
  ) {
    super(`API answered ${status}`);
    this.code = (body as { error?: { code?: string } } | undefined)?.error?.code;
  }
}

// A 4xx answer (404 included) stays the same however often it is asked; a 429 passes (NFR-S7).
export const isFinal = (e: unknown) => e instanceof ApiError && e.status < 500 && e.status !== 429;

// A query's `retry`: failures, 5xx and 429, up to 3 times.
export const retryUnlessFinal = (failures: number, e: Error) => !isFinal(e) && failures < 3;

export const isUnauthenticated = (e: unknown) =>
  e instanceof ApiError && e.status === 401 && e.code === "unauthenticated";
