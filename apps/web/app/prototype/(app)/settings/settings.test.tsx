import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createElement, type ComponentType, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import AppLayout from "../layout";
import SettingsLayout from "./layout";
import IndexPage from "./page";
import WorkspacePage from "./workspace/page";
import MembersPage from "./members/page";
import ApiKeysPage from "./api-keys/page";
import ClientLinksPage from "./client-links/page";
import SocialAccountsPage from "./social-accounts/page";
import UsagePage from "./usage/page";
import NotificationsPage from "./notifications/page";
import DangerPage from "./danger/page";
import { newApiKeySecret } from "@/mocks/settings";

let path = "/prototype/settings";
vi.mock("next/navigation", () => ({
  usePathname: () => path,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}));

type Comp<P> = (props: P) => unknown;
const node = <P extends object>(C: Comp<P>, props: P) =>
  createElement(C as ComponentType<P>, props) as ReactNode;
// The (app) layout gives the shell and the Toaster; the settings layout gives the section list.
const mount = (section: string, Page: Comp<object>) => {
  path = section ? `/prototype/settings/${section}` : "/prototype/settings";
  return render(
    node(AppLayout as Comp<{ children: ReactNode }>, {
      children: node(SettingsLayout as Comp<{ children: ReactNode }>, {
        children: node(Page, {}),
      }),
    }),
  );
};

beforeEach(() => {
  window.matchMedia = ((q: string) => ({
    matches: false,
    media: q,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.scrollIntoView ??= () => {};
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const main = () => within(screen.getByRole("main"));
const dialog = () => within(screen.getByRole("dialog"));
const alert = () => within(screen.getByRole("alertdialog"));
const rows = (name: string) => within(main().getByRole("list", { name })).getAllByRole("listitem");
function choose(trigger: HTMLElement, option: string) {
  fireEvent.click(trigger);
  fireEvent.click(screen.getByRole("option", { name: option }));
}
function show(option: string) {
  if (!screen.queryByRole("combobox", { name: /Show/ }))
    fireEvent.click(screen.getByRole("button", { name: "Prototype states" }));
  choose(screen.getByRole("combobox", { name: /Show/ }), option);
}

describe("settings section list", () => {
  test("settings_index_lists_every_section_and_shows_workspace", () => {
    mount("", IndexPage as Comp<object>);
    const nav = within(main().getByRole("navigation", { name: "Settings" }));
    const hrefs = nav.getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(
      [
        "workspace",
        "members",
        "social-accounts",
        "client-links",
        "api-keys",
        "usage",
        "notifications",
        "danger",
      ].map((s) => `/prototype/settings/${s}`),
    );
    expect(nav.getByRole("link", { name: /Workspace/ })).toHaveAttribute("aria-current", "page");
    expect(nav.getByRole("link", { name: /Social accounts/ })).toHaveTextContent("Token expiring");
    expect(main().getByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
    expect(main().getByRole("heading", { level: 1, name: "Workspace" })).toBeInTheDocument();
  });

  test("settings_section_has_a_back_link_to_the_list", () => {
    mount("members", MembersPage as Comp<object>);
    expect(main().getByRole("link", { name: "Settings" })).toHaveAttribute(
      "href",
      "/prototype/settings",
    );
    expect(main().getByRole("link", { name: /Members/ })).toHaveAttribute("aria-current", "page");
  });
});

describe("FR-L4 workspace", () => {
  test("workspace_save_changes_toasts_and_requires_a_name", () => {
    mount("workspace", WorkspacePage as Comp<object>);
    const name = main().getByRole("textbox", { name: "Workspace name" });
    expect(name).toHaveValue("Sato Hospitality");
    expect(main().getByRole("combobox", { name: "Default time zone" })).toHaveTextContent("London");
    fireEvent.change(name, { target: { value: " " } });
    fireEvent.click(main().getByRole("button", { name: "Save changes" }));
    expect(main().getByText("Enter a name for the workspace.")).toBeInTheDocument();
    expect(screen.queryByText("Changes saved")).toBeNull();
    fireEvent.change(name, { target: { value: "Sato Group" } });
    fireEvent.click(main().getByRole("button", { name: "Save changes" }));
    expect(screen.getByText("Changes saved")).toBeInTheDocument();
  });
});

describe("FR-A3 FR-A5 members", () => {
  test("members_lists_people_with_their_roles", () => {
    mount("members", MembersPage as Comp<object>);
    expect(rows("Members")).toHaveLength(5);
    expect(main().getByText("(you)")).toBeInTheDocument();
    expect(main().getByRole("combobox", { name: "Role for Ken Ito" })).toHaveTextContent("Editor");
    expect(main().queryByRole("combobox", { name: "Role for Maya Sato" })).toBeNull();
    expect(main().getByText("Invited")).toBeInTheDocument();
  });

  test("members_invite_by_email_adds_an_invited_row", async () => {
    mount("members", MembersPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Invite member" }));
    const email = dialog().getByRole("textbox", { name: "Email" });
    fireEvent.change(email, { target: { value: "not an email" } });
    fireEvent.click(dialog().getByRole("button", { name: "Send invite" }));
    expect(dialog().getByText(/Enter an email address/)).toBeInTheDocument();
    fireEvent.change(email, { target: { value: "lee@example.com" } });
    choose(dialog().getByRole("combobox", { name: "Role" }), "Viewer");
    fireEvent.click(dialog().getByRole("button", { name: "Send invite" }));
    expect(await screen.findByText("Invite sent")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(rows("Members")).toHaveLength(6);
    expect(main().getByRole("combobox", { name: "Role for lee@example.com" })).toHaveTextContent(
      "Viewer",
    );
  });

  test("members_change_role_toasts_with_undo", async () => {
    mount("members", MembersPage as Comp<object>);
    choose(main().getByRole("combobox", { name: "Role for Ken Ito" }), "Admin");
    expect(await screen.findByText("Ken Ito is now an admin")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(main().getByRole("combobox", { name: "Role for Ken Ito" })).toHaveTextContent("Editor");
  });

  test("members_remove_asks_first", async () => {
    mount("members", MembersPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Remove Ken Ito" }));
    expect(alert().getByRole("heading", { name: "Remove Ken Ito?" })).toBeInTheDocument();
    fireEvent.click(alert().getByRole("button", { name: "Remove member" }));
    await waitFor(() => expect(main().queryByText("Ken Ito")).toBeNull());
    expect(rows("Members")).toHaveLength(4);
  });
});

describe("FR-A4 API keys", () => {
  test("api_keys_list_shows_name_created_and_last_used", () => {
    mount("api-keys", ApiKeysPage as Comp<object>);
    const [zapier, report] = rows("API keys");
    expect(zapier).toHaveTextContent("Zapier");
    expect(zapier).toHaveTextContent("Created 2 Sep 2026 by Maya Sato");
    expect(zapier).toHaveTextContent("Last used 22 Oct 2026, 09:12");
    expect(report).toHaveTextContent("Never used");
  });

  test("api_keys_create_shows_the_secret_once_then_masks_it", async () => {
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn(async () => {}) } });
    mount("api-keys", ApiKeysPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Create key" }));
    fireEvent.click(dialog().getByRole("button", { name: "Create key" }));
    expect(dialog().getByText("Give the key a name.")).toBeInTheDocument();
    fireEvent.change(dialog().getByRole("textbox", { name: "Name" }), {
      target: { value: "Booking system" },
    });
    fireEvent.click(dialog().getByRole("button", { name: "Create key" }));
    await screen.findByText("Copy your new key");
    expect(dialog().getByRole("textbox", { name: "API key" })).toHaveValue(newApiKeySecret);
    expect(dialog().getByText("You won't see this key again")).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: "Copy" }));
    expect(await dialog().findByRole("button", { name: "Copied" })).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.body.innerHTML).not.toContain(newApiKeySecret);
    const [created] = rows("API keys");
    expect(created).toHaveTextContent("Booking system");
    expect(created).toHaveTextContent("New");
    expect(created).toHaveTextContent(`${newApiKeySecret.slice(0, 12)}••••••••`);
  });

  test("api_keys_revoke_asks_first", async () => {
    mount("api-keys", ApiKeysPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Revoke Zapier" }));
    fireEvent.click(alert().getByRole("button", { name: "Revoke key" }));
    expect(await screen.findByText("Zapier revoked")).toBeInTheDocument();
    expect(rows("API keys")).toHaveLength(1);
  });

  test("api_keys_key_just_created_state_opens_the_secret", () => {
    vi.useFakeTimers();
    mount("api-keys", ApiKeysPage as Comp<object>);
    show("Key just created");
    act(() => vi.runAllTimers());
    expect(dialog().getByRole("textbox", { name: "API key" })).toHaveValue(newApiKeySecret);
  });
});

describe("social accounts", () => {
  test("social_accounts_show_status_per_brand", () => {
    mount("social-accounts", SocialAccountsPage as Comp<object>);
    const nori = within(main().getByRole("list", { name: "Nori Kitchen accounts" }));
    expect(nori.getAllByText("Connected")).toHaveLength(2);
    expect(nori.getByRole("button", { name: "Connect Google Business for Nori Kitchen" }));
    const pulse = within(main().getByRole("list", { name: "Pulse Club accounts" }));
    expect(pulse.getByText("Token expiring 29 Oct")).toBeInTheDocument();
    expect(main().getByText("Pulse Club's LinkedIn connection ends on 29 Oct")).toBeInTheDocument();
  });

  test("social_accounts_reconnect_goes_through_the_partner_and_toasts", () => {
    mount("social-accounts", SocialAccountsPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Reconnect LinkedIn for Pulse Club" }));
    expect(dialog().getByRole("heading", { name: "Reconnect LinkedIn" })).toBeInTheDocument();
    fireEvent.click(dialog().getByRole("button", { name: "Allow" }));
    expect(screen.getByText("LinkedIn reconnected")).toBeInTheDocument();
    const pulse = within(main().getByRole("list", { name: "Pulse Club accounts" }));
    expect(pulse.getByText("Connected")).toBeInTheDocument();
    expect(main().queryByText(/connection ends on/)).toBeNull();
  });

  test("social_accounts_token_expired_state_shows_disconnected", () => {
    mount("social-accounts", SocialAccountsPage as Comp<object>);
    show("Token expired");
    expect(main().getByText("Disconnected")).toBeInTheDocument();
    expect(main().getByText("Pulse Club's LinkedIn is disconnected")).toBeInTheDocument();
  });
});

describe("FR-L3 usage", () => {
  test("usage_shows_each_meter_against_the_plan_limit", () => {
    mount("usage", UsagePage as Comp<object>);
    const meters = rows("Usage this month");
    expect(meters).toHaveLength(5);
    expect(meters[0]).toHaveTextContent("Posts written124 of 300");
    expect(meters[4]).toHaveTextContent("$38.20 of $100");
    expect(main().getAllByRole("progressbar")).toHaveLength(5);
    expect(main().queryByRole("status")).toBeNull();
  });

  test("usage_quota_near_limit_shows_a_warning_banner", () => {
    mount("usage", UsagePage as Comp<object>);
    show("Quota near limit");
    expect(main().getByText("You're close to this month's limits")).toBeInTheDocument();
    expect(main().getByText(/Posts written, Videos made and Spend are over 80%/));
    fireEvent.click(main().getByRole("button", { name: "Ask for a higher limit" }));
    expect(screen.getByText("Request sent")).toBeInTheDocument();
  });
});

describe("FR-G6 notifications", () => {
  test("notifications_show_digest_approvers_and_webhooks", () => {
    mount("notifications", NotificationsPage as Comp<object>);
    expect(main().getByRole("combobox", { name: "Review digest" })).toHaveTextContent(
      "Every morning",
    );
    expect(main().getByRole("switch", { name: /Maya Sato/ })).toBeChecked();
    expect(main().getByRole("switch", { name: /Sam Patel/ })).not.toBeChecked();
    const [ok, failing] = rows("Webhooks").filter(
      (li) => li.closest("ul")?.getAttribute("aria-label") === "Webhooks",
    );
    expect(ok).toHaveTextContent("200 OK");
    expect(failing).toHaveTextContent("Failing");
  });

  test("notifications_add_webhook_and_send_test", async () => {
    mount("notifications", NotificationsPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Add webhook" }));
    const url = dialog().getByRole("textbox", { name: "Address" });
    fireEvent.change(url, { target: { value: "http://insecure.example" } });
    fireEvent.click(dialog().getByRole("button", { name: "Add webhook" }));
    expect(dialog().getByText(/Enter a full https address/)).toBeInTheDocument();
    fireEvent.change(url, { target: { value: "https://new.example/hook" } });
    fireEvent.click(dialog().getByRole("button", { name: "Add webhook" }));
    expect(await screen.findByText("You won't see this secret again")).toBeInTheDocument();
    expect(dialog().getByRole("textbox", { name: "Signing secret" })).toHaveValue(
      "whsec_4be1f07c93a2d85e61b0",
    );
    fireEvent.click(dialog().getByRole("button", { name: "Done" }));
    fireEvent.click(main().getByRole("button", { name: "Send test to https://new.example/hook" }));
    expect(await screen.findByText("Test delivered")).toBeInTheDocument();
  });
});

describe("FR-L5 export and delete", () => {
  test("danger_export_toasts", async () => {
    mount("danger", DangerPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Export data" }));
    expect(await screen.findByText("Export started")).toBeInTheDocument();
    expect(main().getByText(/We're preparing your file/)).toBeInTheDocument();
  });

  test("danger_delete_requires_typing_the_workspace_name", async () => {
    mount("danger", DangerPage as Comp<object>);
    fireEvent.click(main().getByRole("button", { name: "Delete workspace" }));
    const confirm = alert().getByRole("button", { name: "Delete workspace" });
    expect(confirm).toBeDisabled();
    const input = alert().getByRole("textbox", { name: "Type Sato Hospitality to confirm" });
    fireEvent.change(input, { target: { value: "Sato" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(input, { target: { value: "Sato Hospitality" } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    expect(
      await screen.findByText("Sato Hospitality will be deleted on 29 Oct 2026"),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    fireEvent.click(main().getByRole("button", { name: "Cancel deletion" }));
    expect(await main().findByRole("button", { name: "Delete workspace" })).toBeInTheDocument();
  });
});

describe("FR-G5 client links", () => {
  test("fr_g5_create_and_remove_a_link", async () => {
    mount("client-links", ClientLinksPage as Comp<object>);
    const [hana, tom] = rows("Client links");
    expect(hana).toHaveTextContent("Hana Sato");
    expect(within(tom).getByText("Expired")).toBeInTheDocument();
    expect(within(tom).queryByRole("button", { name: /Copy/ })).toBeNull();
    fireEvent.click(main().getByRole("button", { name: "Create link" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("button", { name: "Create link" }));
    expect(dialog.getByText("Enter a name.")).toBeInTheDocument();
    fireEvent.change(dialog.getByLabelText("Who is it for?"), { target: { value: "Ben" } });
    fireEvent.click(dialog.getByRole("button", { name: "Create link" }));
    await waitFor(() => expect(rows("Client links")).toHaveLength(3));
    fireEvent.click(main().getByRole("button", { name: "Remove the link for Ben" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove link" }));
    await waitFor(() => expect(rows("Client links")).toHaveLength(2));
  });
});

test("settings_copy_has_no_exclamation_marks_or_middle_dots", () => {
  const pages: [string, unknown][] = [
    ["workspace", WorkspacePage],
    ["members", MembersPage],
    ["api-keys", ApiKeysPage],
    ["client-links", ClientLinksPage],
    ["social-accounts", SocialAccountsPage],
    ["usage", UsagePage],
    ["notifications", NotificationsPage],
    ["danger", DangerPage],
  ];
  for (const [s, P] of pages) {
    mount(s, P as Comp<object>);
    expect(screen.getByRole("main").textContent, s).not.toMatch(/[!·]/);
    cleanup();
  }
});
