import type { Voice } from "@/components/brand/voice-panel";

const post = (
  n: number,
  caption: string,
  likes: number,
  comments: number,
  rest: Partial<Voice["posts"][number]> = {},
) => ({
  id: `voice-${n}`,
  caption,
  url: null,
  postedAt: `2026-10-${20 - n}T11:00:00Z`,
  likes,
  comments,
  used: true,
  example: false,
  ...rest,
});

// What each brand's Instagram taught us (FR-N3). A brand without an entry is not connected.
export const voices: Record<string, Voice> = {
  "nori-kitchen": {
    connected: true,
    learnedAt: "2026-10-12T09:20:00Z",
    reading: {
      words: ["warm", "plain-spoken", "proud"],
      emoji: "often",
      emojis: ["🍜", "🥟", "🍋"],
      hashtags: ["#norikitchen", "#ramen"],
      typicalLength: 64,
      themes: [
        { name: "The team at work", posts: 14 },
        { name: "On the menu", posts: 21 },
        { name: "The room", posts: 12 },
      ],
      posts: 47,
    },
    posts: [
      post(1, "Broth on since 5am 🍜 Come and see us for lunch. #ramen #norikitchen", 96, 12),
      post(2, "Meet Aiko, who folds every gyoza by hand 🥟 #norikitchen", 141, 23, {
        example: true,
      }),
      post(3, "We're closed on Monday 3 November.", 12, 1, { used: false }),
      post(4, "New on the menu: yuzu miso ramen 🍋 Only while the yuzu lasts. #ramen", 120, 18, {
        example: true,
      }),
      post(5, "Rain outside, steam inside. Counter seats are open tonight.", 58, 4),
      post(6, "Noodles, rolled this morning. That's the post. #norikitchen", 99, 9, {
        example: true,
      }),
    ],
  },
  "pulse-club": { connected: true, learnedAt: null, reading: null, posts: [] },
};
