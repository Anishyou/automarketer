import type {
  Analytics,
  BrandLearnings,
  CampaignPlan,
  CampaignVersion,
  DailyMetric,
  Photo,
} from "@/components/insights/types";
import type { Platform } from "@/components/brand/types";

// Metrics, learnings and campaign plans. Nori Kitchen has 180 days of numbers (90 shown, 90 to
// compare with), Pulse Club three weeks on LinkedIn, Fresh Start none yet.

const photo = (name: string, alt: string): Photo => ({ src: `/mock/assets/${name}.jpg`, alt });
const ramen = photo("tonkotsu-ramen", "A bowl of tonkotsu ramen with egg and spring onion");
const gyoza = photo("gyoza-close-up", "Five pan-fried gyoza on a black plate");
const nigiri = photo("salmon-nigiri", "Two pieces of salmon nigiri on a slate");
const lunch = photo("lunch-set", "A lunch platter of sushi and rolls on a black tray");
const pass = photo("team-at-the-pass", "Chefs' hands plating bowls at the pass");
const counter = photo("omakase-counter", "The wooden counter set for an omakase dinner");
const windows = photo("window-seats", "Window seats with paper lanterns at dusk");
const sake = photo("sake-shelf", "Sake bottles on a wooden shelf");
const roomFull = photo("the-room-full", "The hall full under violet lights");
const bar = photo("the-bar", "The long steel bar with bottles lit from below");

// The last full day before NOW (Thu 22 Oct 2026).
const LAST_DAY = Date.UTC(2026, 9, 21);

// Deterministic daily numbers: a slow upward trend, a weekly rhythm and a little noise.
function series(
  p: Platform,
  days: number,
  o: { reach: number; rate: number; clicks: number; follows: number; week: number[] },
): DailyMetric[] {
  return Array.from({ length: days }, (_, k) => {
    const i = days - 1 - k; // days before LAST_DAY
    const d = new Date(LAST_DAY - i * 864e5);
    const noise = 0.85 + 0.3 * Math.abs(Math.sin((k + 1) * 12.9898 + p.length));
    const reach = Math.round(o.reach * (1 + k * 0.004) * o.week[d.getUTCDay()] * noise);
    return {
      date: d.toISOString().slice(0, 10),
      platform: p,
      reach,
      engagements: Math.round(reach * o.rate * (0.9 + 0.2 * noise)),
      clicks: Math.round(reach * o.clicks * noise),
      followers: Math.round(reach * o.follows * noise),
    };
  });
}

// Sunday first, like Date.getUTCDay.
const restaurantWeek = [0.9, 0.7, 0.75, 0.8, 1, 1.45, 1.3];
const clubWeek = [0.5, 0.3, 0.3, 0.4, 1.2, 1.7, 1.6];

export const analytics: Record<string, Analytics> = {
  "nori-kitchen": {
    brandId: "nori-kitchen",
    connected: ["instagram", "facebook"],
    notConnected: [],
    daily: [
      ...series("instagram", 180, {
        reach: 1350,
        rate: 0.058,
        clicks: 0.006,
        follows: 0.0021,
        week: restaurantWeek,
      }),
      ...series("facebook", 180, {
        reach: 520,
        rate: 0.034,
        clicks: 0.011,
        follows: 0.0012,
        week: restaurantWeek,
      }),
    ],
    topPosts: [
      {
        id: "tp-ramen",
        photo: ramen,
        caption: "Friday night, 6pm. The broth has been going since Thursday.",
        platform: "instagram",
        pillar: "Menu hero",
        format: "Image",
        publishedAt: "2026-10-16T17:00:00Z",
        reach: 9840,
        engagementRate: 8.4,
        saves: 612,
        clicks: 140,
      },
      {
        id: "tp-lunch",
        photo: lunch,
        caption: "The lunch set, £14: ramen, a small plate and green tea.",
        platform: "facebook",
        pillar: "Offers",
        format: "Image",
        publishedAt: "2026-10-19T10:30:00Z",
        reach: 4310,
        engagementRate: 5.6,
        saves: 88,
        clicks: 231,
      },
      {
        id: "tp-gyoza",
        photo: gyoza,
        caption: "Five gyoza, pan-fried until the bottoms crack.",
        platform: "instagram",
        pillar: "Menu hero",
        format: "Carousel",
        publishedAt: "2026-10-09T17:00:00Z",
        reach: 8120,
        engagementRate: 7.9,
        saves: 540,
        clicks: 96,
      },
      {
        id: "tp-pass",
        photo: pass,
        caption: "Ten minutes before the doors open.",
        platform: "instagram",
        pillar: "Behind the scenes",
        format: "Video",
        publishedAt: "2026-10-02T16:00:00Z",
        reach: 7450,
        engagementRate: 6.8,
        saves: 210,
        clicks: 64,
      },
      {
        id: "tp-nigiri",
        photo: nigiri,
        caption: "Salmon nigiri, cut to order.",
        platform: "instagram",
        pillar: "Menu hero",
        format: "Image",
        publishedAt: "2026-09-25T17:00:00Z",
        reach: 6900,
        engagementRate: 7.1,
        saves: 455,
        clicks: 72,
      },
      {
        id: "tp-counter",
        photo: counter,
        caption: "Eight seats, one chef. Omakase on Saturdays.",
        platform: "instagram",
        pillar: "Events",
        format: "Carousel",
        publishedAt: "2026-09-12T11:00:00Z",
        reach: 5200,
        engagementRate: 5.9,
        saves: 190,
        clicks: 118,
      },
      {
        id: "tp-sake",
        photo: sake,
        caption: "A new sake on the shelf. Ask Ken what it goes with.",
        platform: "instagram",
        pillar: "Behind the scenes",
        format: "Image",
        publishedAt: "2026-08-14T17:00:00Z",
        reach: 4020,
        engagementRate: 5.2,
        saves: 130,
        clicks: 38,
      },
      {
        id: "tp-windows",
        photo: windows,
        caption: "Your favourite table, according to the reviews.",
        platform: "facebook",
        pillar: "Social proof",
        format: "Image",
        publishedAt: "2026-08-28T12:00:00Z",
        reach: 3100,
        engagementRate: 4.8,
        saves: 41,
        clicks: 57,
      },
    ],
    best: {
      pillar: { value: "Menu hero", detail: "7.8% engagement, about twice your other pillars" },
      format: { value: "Carousel", detail: "1.6 times the saves of a single image" },
      time: { value: "Friday, 6pm", detail: "Posts then reach 31% more people" },
    },
  },
  "pulse-club": {
    brandId: "pulse-club",
    connected: ["linkedin"],
    notConnected: ["instagram"],
    daily: series("linkedin", 21, {
      reach: 300,
      rate: 0.036,
      clicks: 0.02,
      follows: 0.006,
      week: clubWeek,
    }),
    topPosts: [
      {
        id: "tp-room",
        photo: roomFull,
        caption: "Saturday, 1am. Thank you for filling the room.",
        platform: "linkedin",
        pillar: "The night",
        format: "Image",
        publishedAt: "2026-10-10T10:00:00Z",
        reach: 1240,
        engagementRate: 4.1,
        saves: 12,
        clicks: 38,
      },
      {
        id: "tp-bar",
        photo: bar,
        caption: "Early entry before midnight, every Friday.",
        platform: "linkedin",
        pillar: "Offers",
        format: "Image",
        publishedAt: "2026-10-17T10:00:00Z",
        reach: 860,
        engagementRate: 3.2,
        saves: 6,
        clicks: 51,
      },
    ],
    best: {
      pillar: { value: "The night", detail: "4.1% engagement on LinkedIn" },
      format: { value: "Image", detail: "Your only format so far" },
      time: { value: "Saturday, 10am", detail: "The morning after reaches the most people" },
    },
  },
};

export const learnings: Record<string, BrandLearnings> = {
  "nori-kitchen": {
    brandId: "nori-kitchen",
    updatedAt: "2026-10-19T06:00:00Z",
    nextUpdate: "2026-10-26T06:00:00Z",
    current: [
      {
        id: "ln-closeups",
        text: "Food close-ups get twice the saves of room shots.",
        since: "2026-09-28T06:00:00Z",
        pinned: true,
        evidence: {
          summary: "Your last 3 close-ups averaged 536 saves. Room and counter shots averaged 260.",
          posts: [
            { ...ramen, metric: "612 saves" },
            { ...gyoza, metric: "540 saves" },
            { ...nigiri, metric: "455 saves" },
          ],
        },
      },
      {
        id: "ln-friday",
        text: "Friday at 6pm is your best slot. Keep the week's strongest dish for it.",
        since: "2026-10-05T06:00:00Z",
        pinned: false,
        evidence: {
          summary: "Friday 6pm posts reached 31% more people than your average over 8 weeks.",
          posts: [
            { ...ramen, metric: "9,840 reached" },
            { ...nigiri, metric: "6,900 reached" },
          ],
        },
      },
      {
        id: "ln-price",
        text: "Put the price in lunch posts. They get three times the link clicks.",
        since: "2026-10-19T06:00:00Z",
        pinned: false,
        evidence: {
          summary: "The lunch post with £14 in the caption had 231 clicks. Two without had 70.",
          posts: [{ ...lunch, metric: "231 clicks" }],
        },
      },
      {
        id: "ln-stock",
        text: "Skip photos that look like stock. You turned down 3 posts with them this month.",
        since: "2026-10-19T06:00:00Z",
        pinned: false,
        evidence: {
          summary: "Rejected on 2, 8 and 15 Oct with the reason “Doesn't look like us”.",
          posts: [],
        },
      },
    ],
    history: [
      {
        id: "lh-11am",
        text: "Post lunch offers at 11am, before people decide where to eat.",
        from: "2026-09-07T06:00:00Z",
        to: "2026-10-12T06:00:00Z",
        why: "Replaced: from late September, 11am posts reached fewer people than 6pm ones.",
      },
      {
        id: "lh-slides",
        text: "Carousels work best with 3 slides.",
        from: "2026-08-24T06:00:00Z",
        to: "2026-09-28T06:00:00Z",
        why: "Merged into the close-ups learning.",
      },
      {
        id: "lh-hashtag",
        text: "Use #shoreditch on every post.",
        from: "2026-08-10T06:00:00Z",
        to: "2026-09-14T09:20:00Z",
        why: "Removed by Maya Sato.",
      },
    ],
  },
  "pulse-club": {
    brandId: "pulse-club",
    updatedAt: "2026-10-19T06:00:00Z",
    nextUpdate: "2026-10-26T06:00:00Z",
    current: [
      {
        id: "ln-room",
        text: "A full room gets more clicks than the bar or the line-up.",
        since: "2026-10-19T06:00:00Z",
        pinned: false,
        evidence: {
          summary: "Only 2 posts so far, so this may change as more go out.",
          posts: [
            { ...roomFull, metric: "38 clicks" },
            { ...bar, metric: "51 clicks" },
          ],
        },
      },
    ],
    history: [],
  },
};

const v1: CampaignVersion = {
  version: 1,
  createdAt: "2026-10-12T14:20:00Z",
  tweak: null,
  goal: {
    objective: "More weekday lunch bookings",
    summary: "Fill the 12 to 2 lunch tables Monday to Thursday, when you're about half full.",
  },
  groundedIn: [
    "Lunch posts get the most link clicks of anything you post",
    "Food close-ups get twice the saves of room shots",
    "Instagram reaches about 3 times more people than Facebook for you",
  ],
  audience: {
    summary: "People who work near Redchurch Street and eat out at lunch.",
    details: [
      { label: "Age", value: "24 to 45" },
      { label: "Where", value: "Within 2 km of Redchurch Street, Shoreditch" },
      { label: "Interests", value: "Japanese food, ramen, lunch near work" },
      { label: "Leaves out", value: "People who already follow you" },
    ],
  },
  budget: {
    total: 600,
    days: 28,
    split: [
      { label: "Instagram feed", share: 40 },
      { label: "Facebook feed", share: 40 },
      { label: "Instagram stories", share: 20 },
    ],
  },
  schedule: {
    start: "2026-11-02",
    end: "2026-11-29",
    notes: ["Every day, 10am to 1pm", "Two creatives at a time, swapped after two weeks"],
  },
  reach: null,
  creatives: [
    {
      id: "cr-lunch",
      photo: lunch,
      placement: "Instagram feed",
      headline: "The lunch set, £14",
      copy: "Ramen, a small plate and green tea, ready in 10 minutes. Book a table for 12 or walk in.",
      cta: "Book now",
    },
    {
      id: "cr-ramen",
      photo: ramen,
      placement: "Instagram stories",
      headline: "18 hours of broth",
      copy: "Tonkotsu at lunch, Monday to Thursday. Five minutes from Shoreditch High Street.",
      cta: "Book now",
    },
    {
      id: "cr-gyoza",
      photo: gyoza,
      placement: "Facebook feed",
      headline: "Gyoza with your lunch",
      copy: "Add five gyoza to any lunch set for £4.",
      cta: "See the menu",
    },
  ],
};

const v2: CampaignVersion = {
  ...v1,
  version: 2,
  createdAt: "2026-10-18T10:05:00Z",
  tweak: "Spend more on Instagram, less on Facebook. Weekdays only.",
  budget: {
    total: 600,
    days: 28,
    split: [
      { label: "Instagram feed", share: 50 },
      { label: "Instagram stories", share: 30 },
      { label: "Facebook feed", share: 20 },
    ],
  },
  schedule: {
    start: "2026-11-02",
    end: "2026-11-26",
    notes: ["Monday to Thursday, 9am to 12:30pm", "Paused Friday to Sunday, when you're full"],
  },
  reach: { low: 22000, high: 31000 },
};

export const campaignPlans: Record<string, CampaignPlan> = {
  "nori-kitchen": { brandId: "nori-kitchen", name: "Weekday lunch, November", versions: [v1, v2] },
};

// What "Regenerate with a tweak" returns in the prototype; the tweak text is the user's own.
export const campaignRegenerated: Omit<CampaignVersion, "version" | "createdAt" | "tweak"> = {
  ...v2,
  budget: {
    total: 600,
    days: 28,
    split: [
      { label: "Instagram feed", share: 45 },
      { label: "Instagram stories", share: 40 },
      { label: "Facebook feed", share: 15 },
    ],
  },
  reach: { low: 24000, high: 34000 },
  creatives: [
    v2.creatives[1],
    v2.creatives[0],
    {
      id: "cr-nigiri",
      photo: nigiri,
      placement: "Instagram stories",
      headline: "Nigiri, cut to order",
      copy: "Add two pieces of salmon nigiri to your lunch set for £5.",
      cta: "Book now",
    },
  ],
};
