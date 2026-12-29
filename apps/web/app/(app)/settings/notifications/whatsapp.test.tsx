import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Providers } from "@/app/providers";
import { Toaster } from "@/components/ui/toast";
import { ApiWhatsApp } from "./api-whatsapp";

vi.mock("next/navigation", () => ({
  usePathname: () => "/settings/notifications",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const NUMBER = "+33612345678";
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
const refused = (status: number, code: string) =>
  json(status, { error: { code, message: "No", details: {}, request_id: "r" } });

let state: { available: boolean; phone: string | null; waiting_for: string | null };
let answers: Record<string, () => Response>; // by method; else the call works
let sent: [string, unknown][];

beforeEach(() => {
  state = { available: true, phone: null, waiting_for: null };
  answers = {};
  sent = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    if (request.method === "GET") return json(200, state);
    const body = await request.text();
    sent.push([request.method, body && JSON.parse(body)]);
    if (answers[request.method]) return answers[request.method]();
    if (request.method === "PUT") state = { ...state, waiting_for: NUMBER };
    if (request.method === "POST") state = { ...state, phone: NUMBER, waiting_for: null };
    if (request.method === "DELETE") {
      state = { ...state, phone: null, waiting_for: null };
      return new Response(null, { status: 204 });
    }
    return json(200, state);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = () =>
  render(
    <Providers>
      <Toaster>
        <ApiWhatsApp workspaceId="w1" />
      </Toaster>
    </Providers>,
  );
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

test("fr_g7_a_number_is_connected_with_the_code_it_got", async () => {
  show();
  await screen.findByRole("heading", { name: "WhatsApp" });
  type("Your WhatsApp number", "06 12 34 56 78");
  press("Send code");
  expect(await screen.findByText(/^Enter a number with its country code/)).toBeInTheDocument();
  expect(sent).toEqual([]);
  type("Your WhatsApp number", "+33 6 12 34 56 78");
  press("Send code");
  expect(await screen.findByLabelText("6-digit code")).toHaveAccessibleDescription(
    `We sent it to ${NUMBER} on WhatsApp. It works for 10 minutes.`,
  );
  type("6-digit code", "123");
  press("Confirm");
  expect(await screen.findByText("Enter the 6 digits of the code.")).toBeInTheDocument();
  type("6-digit code", "123456");
  press("Confirm");
  expect(await screen.findByText(NUMBER)).toBeInTheDocument();
  expect(screen.queryByLabelText("6-digit code")).not.toBeInTheDocument();
  expect(sent).toEqual([
    ["PUT", { phone: "+33 6 12 34 56 78" }],
    ["POST", { code: "123456" }],
  ]);
  press("Disconnect");
  expect(await screen.findByLabelText("Your WhatsApp number")).toBeInTheDocument();
});

test("fr_g7_a_refused_code_says_why_and_a_new_one_can_be_sent", async () => {
  state.waiting_for = NUMBER;
  answers.POST = () => refused(422, "wrong_code");
  show();
  await screen.findByLabelText("6-digit code");
  type("6-digit code", "123456");
  press("Confirm");
  expect(await screen.findByText("That code isn't right.")).toBeInTheDocument();
  press("Send a new code");
  await waitFor(() => expect(sent.at(-1)).toEqual(["PUT", { phone: NUMBER }]));
  await waitFor(() => expect(screen.queryByText("That code isn't right.")).toBeNull());
  press("Use another number");
  expect(screen.getByLabelText("Your WhatsApp number")).toBeInTheDocument();
  answers.PUT = () => refused(429, "rate_limited");
  type("Your WhatsApp number", NUMBER);
  press("Send code");
  expect(
    await screen.findByText("Too many WhatsApp messages today. Try tomorrow."),
  ).toBeInTheDocument();
});

test("fr_g7_the_section_is_left_out_without_whatsapp", async () => {
  state.available = false;
  const { container } = show();
  await new Promise((r) => setTimeout(r, 50));
  expect(container).not.toHaveTextContent("WhatsApp");
});
