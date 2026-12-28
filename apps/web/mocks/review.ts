import type { AssetSource } from "@/components/assets/types";
import type { Platform } from "@/components/brand/types";
import type { ReviewFlag } from "@/components/post/types";

// The posts waiting for approval: two for Nori Kitchen and one for Pulse Club, matching each
// brand's needsReview count and next post on the brand list. The optional fields carry what the
// review queue shows beyond the email and landing pages.
export type ReviewPostFixture = {
  id: string;
  brandId: string;
  at: string;
  platforms: Platform[];
  photo: { src: string; alt: string };
  slides?: string[]; // a carousel's photos after `photo`
  caption: string;
  hashtags: string[];
  pillar: string;
  why: string;
  flags?: ReviewFlag[];
  altText?: string;
  visualSource?: AssetSource | "none";
  visualReason?: string;
  aiGenerated?: boolean;
  firstComment?: string;
  autoApproveAt?: string; // on autopilot
};

export const reviewPosts: ReviewPostFixture[] = [
  {
    id: "post-nori-fri",
    brandId: "nori-kitchen",
    at: "2026-10-23T17:00:00Z",
    platforms: ["instagram", "facebook"],
    photo: {
      src: "/mock/assets/tonkotsu-ramen.jpg",
      alt: "A bowl of tonkotsu ramen with egg and spring onion",
    },
    caption:
      "Friday night, 6pm. The broth has been going since Thursday. Tonkotsu, chashu, a soft egg and nothing to prove. Walk-ins welcome until 10.",
    hashtags: ["ramen", "shoreditch", "fridaynight"],
    pillar: "Behind the counter",
    why: "Your Friday evening posts reach 31% more people than any other slot.",
    visualSource: "owner",
    visualReason: "Your own photo of the dish, used the least so far.",
    firstComment: "Walk-ins until 10, no booking needed.",
  },
  {
    id: "post-nori-sat",
    brandId: "nori-kitchen",
    at: "2026-10-24T17:30:00Z",
    platforms: ["instagram"],
    photo: {
      src: "/mock/assets/salmon-nigiri.jpg",
      alt: "Salmon nigiri on a slate",
    },
    slides: ["/mock/assets/omakase-counter.jpg", "/mock/assets/sake-shelf.jpg"],
    caption:
      "Salmon nigiri, cut to order at the counter. Eight seats, no rush. Book the 7pm sitting or try your luck at the door.",
    hashtags: ["sushi", "omakase", "londonfood"],
    pillar: "On the menu",
    why: "Close-ups of food get you the most saves, and Saturday is your busiest booking day.",
    visualSource: "owner",
    visualReason: "A close-up from the owner; close-ups get the most saves.",
    flags: [
      {
        level: "warn",
        code: "unsupported_claim",
        message: "A claim the brand facts don't support: the profile has no 7pm sitting.",
        match: "Book the 7pm sitting",
      },
    ],
  },
  {
    id: "post-pulse-fri",
    brandId: "pulse-club",
    at: "2026-10-23T19:00:00Z",
    autoApproveAt: "2026-10-22T08:12:00Z",
    platforms: ["linkedin"],
    photo: {
      src: "/mock/assets/the-bar.jpg",
      alt: "The bar lit up before doors open",
    },
    caption:
      "We're hiring bar staff for the winter season. Late nights, good music and a team that has your back. Apply by 6 November.",
    hashtags: ["hiring", "berlinjobs", "nightlife"],
    pillar: "Team",
    why: "Hiring posts get the most replies on LinkedIn, and your followers are online on Friday evenings.",
    visualSource: "generated",
    visualReason: "No photo of the team yet, so we made one for this post.",
    aiGenerated: true,
  },
];
