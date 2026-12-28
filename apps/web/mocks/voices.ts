import type { WizardVoice } from "@/components/brand/onboarding-wizard";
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
    example:
      "The broth has been on since dawn, and the first bowl is always our favourite. Come in and share it with us.",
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
  "pulse-club": { connected: true, example: null, learnedAt: null, reading: null, posts: [] },
};

// The Voice step's captions (FR-N4): one idea in three tones, and another set for "Show three
// others".
export const voiceSamples: Record<string, Pick<WizardVoice, "idea" | "captions">[]> = {
  "nori-kitchen": [
    {
      idea: "The first bowl of the day",
      captions: [
        {
          tone: "Warm",
          caption:
            "The broth has been on since dawn, and the first bowl is always our favourite. Come in and share it with us.",
        },
        {
          tone: "Playful",
          caption:
            "Our broth got up at 5am so you didn't have to. The least you can do is show up hungry. 🍜",
        },
        {
          tone: "Matter-of-fact",
          caption: "Broth simmered since 5am. Noodles made today. Doors open at noon.",
        },
      ],
    },
    {
      idea: "Gyoza folded by hand",
      captions: [
        {
          tone: "Proud",
          caption: "Every gyoza here is folded by hand, forty pleats a minute. You can taste it.",
        },
        {
          tone: "Cheeky",
          caption: "Yes, we fold them all by hand. No, we won't share the last one. 🥟",
        },
        {
          tone: "Calm",
          caption: "Flour, water, a quiet kitchen. Gyoza take their time, and so can you.",
        },
      ],
    },
  ],
  "fresh-start": [
    {
      idea: "Half an hour that is only yours",
      captions: [
        {
          tone: "Warm",
          caption:
            "Half an hour in our chair is half an hour that's only yours. We'll put the kettle on.",
        },
        {
          tone: "Playful",
          caption:
            "Your fringe has been making its own decisions again. Let's have a word with it. ✂️",
        },
        {
          tone: "Matter-of-fact",
          caption: "Cut, wash, dry. Half an hour in Ancoats, by appointment.",
        },
      ],
    },
    {
      idea: "The same stylist every visit",
      captions: [
        {
          tone: "Friendly",
          caption: "Same chair, same stylist, every visit. We remember how you like it.",
        },
        {
          tone: "Upbeat",
          caption: "Hello again! Your stylist already knows about the cowlick, so just sit back.",
        },
        { tone: "Plain", caption: "One stylist, every visit. No explaining from scratch." },
      ],
    },
  ],
};
