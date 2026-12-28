// The API's origin, apart from the client so middleware.ts doesn't bundle it. `next build` inlines it.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:5110";
