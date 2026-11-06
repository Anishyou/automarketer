import createClient from "openapi-fetch";
import type { paths } from "./schema";

// The only way the web app calls the API. The session cookie belongs to the API origin, so every
// request carries credentials; fetch is looked up per call so tests can stub it.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";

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

export const isUnauthenticated = (e: unknown) =>
  e instanceof ApiError && e.status === 401 && e.code === "unauthenticated";
