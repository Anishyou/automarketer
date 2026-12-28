import { expect, test as base } from "@playwright/test";

export { expect, type Page } from "@playwright/test";

// Every spec imports `test` from here: it fails when the Content-Security-Policy blocked anything
// on any page of the test (NFR-S4), such as a photo, a video or an API call.
export const test = base.extend<{ cspBlocks: string[]; noCspBlocks: void }>({
  // What the policy blocked so far; a test that expects a block empties the list itself.
  cspBlocks: async ({}, provide) => {
    await provide([]);
  },
  noCspBlocks: [
    async ({ context, cspBlocks }, provide) => {
      context.on("console", (message) => {
        if (message.text().includes("Content Security Policy")) cspBlocks.push(message.text());
      });
      await provide();
      expect(cspBlocks, "blocked by the Content-Security-Policy").toEqual([]);
    },
    { auto: true },
  ],
});
