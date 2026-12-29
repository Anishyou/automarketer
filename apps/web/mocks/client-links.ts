import type { ClientLink } from "@/components/settings/client-links-settings";

// Nori Kitchen's client review links, and what the page of the first one shows: the brand's posts
// in review. The addresses are made up.
export const clientReviewToken = "nori-client";
export const clientLinks: ClientLink[] = [
  {
    id: "cl-hana",
    name: "Hana Sato",
    url: `https://automarketer.example/c/${clientReviewToken}`,
    expiresAt: "2026-11-18T09:00:00Z",
    lastOpenedAt: "2026-10-21T18:20:00Z",
  },
  {
    id: "cl-tom",
    name: "Tom, front of house",
    url: "https://automarketer.example/c/nori-client-tom",
    expiresAt: "2026-10-15T09:00:00Z",
    lastOpenedAt: null,
  },
];
export const clientComment = {
  postId: "post-nori-sat",
  author: "Hana Sato",
  body: "Can we say the 7pm sitting is nearly full?",
  at: "2026-10-21T18:24:00Z",
};
