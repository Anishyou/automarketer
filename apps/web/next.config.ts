import type { NextConfig } from "next";

// The Content-Security-Policy differs per request, so middleware.ts sends it.
const securityHeaders = [
  // No includeSubDomains: the app may sit on a domain whose other hosts are not ours to pin.
  { key: "Strict-Transport-Security", value: "max-age=63072000" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  headers: async () => [{ source: "/:path*", headers: securityHeaders }],
};

export default nextConfig;
