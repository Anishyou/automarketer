import { beforeEach, describe, expect, test, vi } from "vitest";

const redirect = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ redirect }));

import Home from "./page";

beforeEach(() => redirect.mockReset());

describe("FR-M1 root redirects", () => {
  test("ac14_root_redirects_to_brands", () => {
    Home();
    expect(redirect).toHaveBeenCalledWith("/brands");
  });
});
