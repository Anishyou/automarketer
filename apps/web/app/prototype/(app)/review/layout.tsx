import type { Metadata } from "next";

// The page holds the prototype's state, so it is a client component and the title lives here.
export const metadata: Metadata = { title: "Review · AutoMarketer" };

export default function ReviewLayout({ children }: { children: React.ReactNode }) {
  return children;
}
