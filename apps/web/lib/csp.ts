// The Content-Security-Policy every page is sent with (NFR-S4), built per request in middleware.ts.

type Options = {
  nonce: string;
  apiUrl: string; // NEXT_PUBLIC_API_URL: API calls, and signed media with STORAGE_BACKEND=local
  mediaOrigin?: string; // MEDIA_ORIGIN: where signed media comes from with STORAGE_BACKEND=s3
  dev?: boolean; // `next dev` compiles with eval
};

export function contentSecurityPolicy({ nonce, apiUrl, mediaOrigin, dev = false }: Options) {
  const api = new URL(apiUrl).origin;
  const media = mediaOrigin ? `${api} ${exactOrigin(mediaOrigin)}` : api;
  return [
    "default-src 'self'",
    // Only scripts carrying this response's nonce run, and what they load in turn.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    // Components set style attributes and Radix adds <style> elements, neither with a nonce.
    "style-src 'self' 'unsafe-inline'",
    `img-src 'self' blob: data: ${media}`, // blob: previews of files being uploaded
    `media-src 'self' ${media}`,
    `connect-src 'self' ${api}`,
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

// A typo here would only show as missing photos, and a stray ";" would add a directive.
function exactOrigin(value: string) {
  if (!/^https?:\/\/[A-Za-z0-9.-]+(:\d{1,5})?$/.test(value)) {
    throw new Error("MEDIA_ORIGIN must be http(s)://host[:port], with no path or trailing slash");
  }
  return value;
}
