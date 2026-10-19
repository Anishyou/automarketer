import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AutoMarketer",
  description: "Your website, turned into a running social-media presence.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
