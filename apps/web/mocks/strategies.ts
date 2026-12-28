import type { Strategy } from "./types";

const auto = (perWeek: number) => ({ perWeek, auto: true, days: [], time: "18:00" });

export const strategies: Record<string, Strategy> = {
  "nori-kitchen": {
    brandId: "nori-kitchen",
    objective: "conversions",
    cadence: { instagram: auto(2), facebook: auto(1), google_business: auto(1) },
    pillars: [
      {
        name: "Menu hero",
        angles: ["One dish, close up, with what's in it", "The broth, 18 hours in"],
      },
      {
        name: "Behind the scenes",
        angles: ["Prep before the doors open", "Who makes the noodles", "Tasting a new sake"],
      },
      { name: "Offers", angles: ["The weekday lunch set", "A seasonal special"] },
      { name: "Events", angles: ["Halloween ramen night", "A sake tasting evening"] },
      { name: "Social proof", angles: ["A regular's favourite order", "A review in their words"] },
    ],
    languages: [
      { name: "English", on: true },
      { name: "Japanese", on: false },
    ],
    mix: { images: 60, carousels: 20, videos: 20 },
    country: "GB",
    autopilot: false,
    proposed: false,
    savedAt: "2026-10-14T11:10:00Z",
  },
  "pulse-club": {
    brandId: "pulse-club",
    objective: "awareness",
    cadence: {
      instagram: { perWeek: 3, auto: false, days: ["thu", "fri", "sat"], time: "20:00" },
      linkedin: { perWeek: 2, auto: false, days: ["thu", "fri", "sat"], time: "20:00" },
    },
    pillars: [
      { name: "Line-up", angles: ["This weekend's DJs", "A resident's first record"] },
      { name: "The night", angles: ["The room before doors", "Sound check"] },
      { name: "Offers", angles: ["Early entry before midnight", "Residents night price"] },
      { name: "Crew", angles: ["Meet the door team", "The lighting desk"] },
    ],
    languages: [
      { name: "English", on: true },
      { name: "German", on: true },
    ],
    mix: { images: 50, carousels: 20, videos: 30 },
    country: "GB",
    autopilot: false,
    proposed: false,
    savedAt: "2026-10-06T16:00:00Z",
  },
  "fresh-start": {
    brandId: "fresh-start",
    objective: "leads",
    cadence: { instagram: auto(2), google_business: auto(1) },
    pillars: [
      { name: "Before and after", angles: ["A colour change, start to finish", "A big cut"] },
      { name: "Meet the team", angles: ["Who does colour", "A day at the front desk"] },
      { name: "Offers", angles: ["Thursday late appointments", "First visit price"] },
      { name: "Hair care tips", angles: ["Keeping colour bright", "Blow-dry at home"] },
    ],
    languages: [{ name: "English", on: true }],
    mix: { images: 70, carousels: 30, videos: 0 },
    country: "GB",
    autopilot: false,
    proposed: true,
    savedAt: null,
  },
};
