import { NextResponse, type NextRequest } from "next/server";
import { API_URL } from "@/lib/api/url";
import { contentSecurityPolicy } from "@/lib/csp";

// Next.js reads the nonce from the request's policy and puts it on its own scripts; the root
// layout reads x-nonce for the theme script. No matcher: any path without a file behind it, even
// under /_next/static, answers with an app page, so every path needs the policy.
export function middleware(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const policy = contentSecurityPolicy({
    nonce,
    apiUrl: API_URL,
    mediaOrigin: process.env.MEDIA_ORIGIN,
    dev: process.env.NODE_ENV === "development",
  });
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}
