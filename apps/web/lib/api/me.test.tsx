import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { useMembership } from "./me";

vi.mock("@/components/shell/app-shell", () => ({
  useShellBrand: () => ({ brand: { workspaceId: "w2" }, loading: false }),
}));

const member = (id: string, role: string) => ({ workspace_id: id, workspace_name: id, role });
const brand = (id: string) => ({
  id,
  name: id,
  website_url: null,
  vertical: null,
  timezone: "UTC",
  colour: null,
  covers: [],
  next_post: null,
  needs_review: 0,
  accounts: [],
});
let asked: string[];
const given = (memberships: unknown[]) => {
  asked = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const path = new URL(request.url).pathname;
    asked.push(path);
    const items = path.includes("/w1/") ? [brand("b1")] : [brand("b2")];
    const body = path === "/v1/me" ? { id: "u", memberships } : { items, next_cursor: null };
    return new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });
  });
};
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Role({ brandId }: { brandId?: string }) {
  return <p>{useMembership(brandId)?.role ?? "unknown"}</p>;
}
const mount = (brandId?: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Role brandId={brandId} />
    </QueryClientProvider>,
  );

test("fr_a3_the_role_is_the_one_in_the_brands_workspace", async () => {
  given([member("w1", "owner"), member("w2", "viewer")]);
  mount("b2");
  expect(await screen.findByText("viewer")).toBeInTheDocument();
  cleanup();
  mount("b1");
  expect(await screen.findByText("owner")).toBeInTheDocument();
  cleanup();
  mount(); // the brand the switcher shows
  expect(await screen.findByText("viewer")).toBeInTheDocument();
});

test("fr_a3_with_one_workspace_no_brand_list_is_read", async () => {
  given([member("w1", "editor")]);
  mount("b1");
  expect(await screen.findByText("editor")).toBeInTheDocument();
  expect(asked).toEqual(["/v1/me"]);
});
