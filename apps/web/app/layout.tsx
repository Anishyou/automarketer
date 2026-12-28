import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import { themeScript } from "@/components/shell/theme";
import { Providers } from "./providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "AutoMarketer",
  description: "Your website, turned into a running social-media presence.",
};

export const viewport: Viewport = {
  viewportFit: "cover",
};

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  // From middleware.ts. Reading it renders every page per request, which a nonce needs: a page
  // built ahead of time would carry no nonce and its scripts would be blocked (NFR-S4).
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    // The theme script sets the dark class before React hydrates.
    <html lang="en" suppressHydrationWarning>
      <head>
        {/* Browsers hide the nonce attribute from scripts, so hydration sees a different one. */}
        <script
          nonce={nonce}
          suppressHydrationWarning
          dangerouslySetInnerHTML={{ __html: themeScript }}
        />
      </head>
      <body className="antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
