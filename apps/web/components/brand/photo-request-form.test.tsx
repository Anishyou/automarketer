import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Toaster } from "@/components/ui/toast";
import { photoRequestError, PhotoRequestForm, recipient } from "./photo-request-form";

beforeEach(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});
afterEach(cleanup);

const form = (whatsapp: boolean) => {
  const onSend = vi.fn(async () => undefined);
  render(
    <Toaster>
      <PhotoRequestForm
        defaultEmail=""
        whatsapp={whatsapp}
        shots={[]}
        basePath=""
        sent={null}
        onSend={onSend}
      />
    </Toaster>,
  );
  const send = (value: string) => {
    fireEvent.change(screen.getByLabelText("Send to"), { target: { value } });
    fireEvent.click(screen.getByRole("button", { name: "Send link" }));
  };
  return { onSend, send };
};

test("fr_n1_the_link_goes_to_an_email_or_a_whatsapp_number", async () => {
  const { onSend, send } = form(true);
  send("06 12 34 56 78");
  expect(await screen.findByText(/^Enter a number with its country code/)).toBeInTheDocument();
  send("owner");
  expect(await screen.findByText("Enter an email like name@example.com.")).toBeInTheDocument();
  expect(onSend).not.toHaveBeenCalled();
  send(" +33 6 12 34 56 78 ");
  await waitFor(() =>
    expect(onSend).toHaveBeenLastCalledWith({ to: "+33 6 12 34 56 78", pin: false }),
  );
  expect(recipient("+33 6 12 34 56 78")).toEqual({ phone: "+33 6 12 34 56 78" });
  expect(recipient("a@b.co")).toEqual({ email: "a@b.co" });
});

test("fr_n1_without_whatsapp_only_an_email_works", async () => {
  const { onSend, send } = form(false);
  expect(screen.getByLabelText("Send to")).toHaveAttribute("type", "email");
  send("+33 6 12 34 56 78");
  expect(await screen.findByText("Enter an email like name@example.com.")).toBeInTheDocument();
  expect(onSend).not.toHaveBeenCalled();
});

test("fr_n1_a_refused_number_gets_its_own_message", () => {
  expect(photoRequestError(422, "validation_error", "+33")).toMatch(/country code/);
  expect(photoRequestError(422, "validation_error", "a@b.co")).toMatch(/name@example\.com/);
  expect(photoRequestError(502, "message_failed", "+33")).toMatch(/WhatsApp message/);
  expect(photoRequestError(429, "rate_limited", "a@b.co")).toMatch(/Couldn't send the link/);
});
