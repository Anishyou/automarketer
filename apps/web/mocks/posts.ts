import type { Post, VideoTemplate } from "@/components/post/types";
import { reviewPosts } from "./review";

// Every planned post for Nori Kitchen and Pulse Club, from Mon 19 Oct (this week) to 19 Nov.
// The three in review.ts are the ones still waiting for approval. Times are UTC: London is
// UTC+1 and Berlin UTC+2 until the clocks change on Sun 25 Oct.

const generated = (at: string) => ({ what: "Generated" as const, by: "AutoMarketer", at });
const approved = (at: string, by = "Maya Sato") => ({ what: "Approved" as const, by, at });
const edited = (at: string, by = "Ken Ito") => ({ what: "Edited" as const, by, at });

// The rendered slideshow video the prototype plays, and its poster (the first scene photo).
export const slideshowClip = {
  src: "/mock/assets/ramen-slideshow.mp4",
  poster: "/mock/assets/tonkotsu-ramen.jpg",
};

const waiting: Post[] = reviewPosts.map((p) => ({
  ...p,
  format: "Image",
  status: "needs_review",
  history: [generated("2026-10-19T06:00:00Z")],
  attempts: [],
  liveUrl: null,
  metrics: null,
}));

export const posts: Post[] = [
  {
    id: "post-nori-lunch",
    brandId: "nori-kitchen",
    at: "2026-10-19T11:00:00Z",
    platforms: ["instagram", "facebook"],
    photo: { src: "/mock/assets/lunch-set.jpg", alt: "The weekday lunch set on a tray" },
    caption:
      "The weekday lunch set is back for winter. Miso soup, rice, pickles and a main of your choice, ready in ten minutes. Monday to Friday, 12 to 3.",
    hashtags: ["lunch", "shoreditch", "ramen"],
    pillar: "Offers",
    format: "Image",
    status: "published",
    variants: {
      facebook:
        "The weekday lunch set is back for winter. Miso soup, rice, pickles and a main of your choice, ready in ten minutes, so you are back at your desk with time to spare. Monday to Friday, 12 to 3, at 14 Redchurch Street. No booking needed for lunch.",
    },
    history: [
      generated("2026-10-12T06:00:00Z"),
      edited("2026-10-13T09:12:00Z"),
      approved("2026-10-13T09:40:00Z"),
    ],
    attempts: [
      { at: "2026-10-19T11:00:00Z", platform: "instagram", ok: true },
      { at: "2026-10-19T11:00:00Z", platform: "facebook", ok: true },
    ],
    liveUrl: "https://www.instagram.com/p/DNoriLunch19/",
    metrics: { reach: 2840, likes: 196, clicks: 41 },
  },
  {
    id: "post-nori-gyoza",
    brandId: "nori-kitchen",
    at: "2026-10-21T17:00:00Z",
    platforms: ["instagram"],
    photo: {
      src: "/mock/assets/gyoza-close-up.jpg",
      alt: "Pan-fried gyoza, close up, with dipping sauce",
    },
    caption:
      "Gyoza, pleated by hand every morning. Crisp on the bottom, soft on top. Six for 7 pounds, or add them to any bowl.",
    hashtags: ["gyoza", "londonfood", "dumplings"],
    pillar: "On the menu",
    format: "Image",
    status: "failed",
    history: [generated("2026-10-12T06:00:00Z"), approved("2026-10-14T18:05:00Z")],
    attempts: [
      {
        at: "2026-10-21T17:00:00Z",
        platform: "instagram",
        ok: false,
        reason: "Instagram didn't respond in time.",
      },
      {
        at: "2026-10-21T17:10:00Z",
        platform: "instagram",
        ok: false,
        reason: "Instagram didn't respond in time. We stopped after two tries.",
      },
    ],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-pulse-friday",
    brandId: "pulse-club",
    at: "2026-10-20T16:00:00Z",
    platforms: ["linkedin"],
    photo: { src: "/mock/assets/the-room-full.jpg", alt: "The club floor full on a Saturday" },
    caption:
      "Last Saturday we hit capacity by midnight for the third week running. Thank you to the 40 people behind the bar, the door and the decks who make it work. Next up: our winter residency with three new resident DJs, announced next week.",
    hashtags: ["nightlife", "berlin", "teamwork"],
    pillar: "Team",
    format: "Image",
    status: "published",
    history: [generated("2026-10-12T06:00:00Z"), approved("2026-10-15T08:30:00Z", "Ken Ito")],
    attempts: [{ at: "2026-10-20T16:00:00Z", platform: "linkedin", ok: true }],
    liveUrl: "https://www.linkedin.com/feed/update/urn:li:activity:7254000000000000001/",
    metrics: { reach: 1310, likes: 88, clicks: 17 },
  },
  ...waiting,
  {
    id: "post-nori-halloween",
    brandId: "nori-kitchen",
    at: "2026-10-27T18:00:00Z",
    platforms: ["instagram", "facebook"],
    photo: { src: "/mock/assets/room-at-night.jpg", alt: "The dining room at night, lanterns lit" },
    caption:
      "Halloween ramen night is on Saturday. Pumpkin miso broth, black garlic oil and the lanterns lit from 6. Twenty seats left for the 8pm sitting.",
    hashtags: ["halloween", "ramen", "shoreditch"],
    pillar: "Events",
    format: "Image",
    status: "scheduled",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-20T08:15:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-nori-lanterns",
    brandId: "nori-kitchen",
    at: "2026-10-29T19:00:00Z",
    platforms: ["instagram", "facebook"],
    photo: {
      src: "/mock/assets/team-at-the-pass.jpg",
      alt: "The kitchen team at the pass during service",
    },
    caption:
      "Carving lanterns with the kitchen team before Saturday. Ten pumpkins, three knives and one very patient head chef.",
    hashtags: ["behindthescenes", "halloween", "kitchenlife"],
    pillar: "Behind the scenes",
    format: "Video",
    status: "scheduled",
    history: [
      generated("2026-10-19T06:00:00Z"),
      edited("2026-10-20T10:02:00Z"),
      approved("2026-10-20T10:30:00Z"),
    ],
    attempts: [],
    liveUrl: null,
    metrics: null,
    clip: slideshowClip,
    video: {
      template: "clean",
      voice: true,
      music: true,
      scenes: [
        { assetId: "nk-team", caption: "Saturday is Halloween ramen night", voiceOver: null },
        { assetId: "nk-room-night", caption: "Ten pumpkins, three knives", voiceOver: null },
        { assetId: "nk-ramen", caption: "Pumpkin miso broth, one night only", voiceOver: null },
        { assetId: "nk-front-door", caption: "Book the 8pm sitting", voiceOver: null },
      ],
    },
  },
  {
    id: "post-nori-menu",
    brandId: "nori-kitchen",
    at: "2026-10-31T11:00:00Z",
    platforms: ["instagram"],
    photo: {
      src: "/mock/assets/window-seats.jpg",
      alt: "Window seats with paper lanterns at dusk",
    },
    caption:
      "Tonight's Halloween menu, dish by dish. Swipe for the pumpkin miso ramen, the black sesame gyoza and the yuzu sorbet.",
    hashtags: ["halloween", "menu", "londonfood"],
    pillar: "Events",
    format: "Carousel",
    status: "scheduled",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-20T08:16:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-nori-omakase",
    brandId: "nori-kitchen",
    at: "2026-11-03T18:00:00Z",
    platforms: ["instagram"],
    photo: { src: "/mock/assets/omakase-counter.jpg", alt: "The omakase counter set for service" },
    caption:
      "Eight seats, one chef, twelve courses. The omakase counter takes bookings for November from today.",
    hashtags: ["omakase", "sushi", "londonfood"],
    pillar: "On the menu",
    format: "Image",
    status: "approved",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-21T12:00:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-pulse-residency",
    brandId: "pulse-club",
    at: "2026-11-06T17:00:00Z",
    platforms: ["linkedin"],
    photo: { src: "/mock/assets/the-bar.jpg", alt: "The bar lit up before doors open" },
    caption:
      "Meet our winter residents. Three DJs, twelve Saturdays and a sound system we rebuilt over the summer. Tickets for the first night go on sale on Monday.",
    hashtags: ["berlin", "music", "events"],
    pillar: "Events",
    format: "Image",
    status: "approved",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-21T09:00:00Z", "Ken Ito")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-nori-bonfire",
    brandId: "nori-kitchen",
    at: "2026-11-05T17:00:00Z",
    platforms: ["facebook"],
    photo: { src: "/mock/assets/the-room-full.jpg", alt: "The room full on a busy evening" },
    caption:
      "Bonfire night plans? Warm up first. A regular's order: tonkotsu, extra egg, a plate of gyoza and a hot sake. Open until 11 tonight.",
    hashtags: ["bonfirenight", "ramen"],
    pillar: "Social proof",
    format: "Image",
    status: "approved",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-21T12:01:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-nori-gyoza-fillings",
    brandId: "nori-kitchen",
    at: "2026-11-10T18:00:00Z",
    platforms: ["instagram"],
    photo: { src: "/mock/assets/gyoza-close-up.jpg", alt: "Pan-fried gyoza, close up" },
    caption:
      "Five gyoza, five fillings. Pork and cabbage, prawn, mushroom, kimchi and the new winter squash.",
    hashtags: ["gyoza", "newmenu"],
    pillar: "On the menu",
    format: "Carousel",
    status: "approved",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-21T12:02:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-nori-sake",
    brandId: "nori-kitchen",
    at: "2026-11-12T19:00:00Z",
    platforms: ["instagram", "facebook"],
    photo: { src: "/mock/assets/sake-shelf.jpg", alt: "A shelf of sake bottles" },
    caption:
      "Sake tasting evening on 19 November. Six sakes, six small plates, twenty seats. Our sommelier picks the winter list live.",
    hashtags: ["sake", "tasting", "shoreditch"],
    pillar: "Events",
    format: "Image",
    status: "approved",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-21T12:03:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
  {
    id: "post-nori-nigiri",
    brandId: "nori-kitchen",
    at: "2026-11-17T18:00:00Z",
    platforms: ["instagram"],
    photo: { src: "/mock/assets/salmon-nigiri.jpg", alt: "Salmon nigiri on a slate" },
    caption: "Winter salmon is in. Nigiri, cut to order, at the counter from tonight.",
    hashtags: ["sushi", "nigiri"],
    pillar: "On the menu",
    format: "Image",
    status: "approved",
    history: [generated("2026-10-19T06:00:00Z"), approved("2026-10-21T12:04:00Z")],
    attempts: [],
    liveUrl: null,
    metrics: null,
  },
];

// The API's three templates (FR-F7).
export const videoTemplates: VideoTemplate[] = [
  { id: "clean", label: "Clean", description: "Small text in a dark box at the bottom" },
  { id: "bold", label: "Bold", description: "Large capitals on a band in your colour" },
  { id: "story", label: "Story", description: "Dark text on a white label near the top" },
];
