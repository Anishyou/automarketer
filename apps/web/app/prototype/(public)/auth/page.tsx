import type { Metadata } from "next";
import { formatInTimeZone } from "date-fns-tz";
import { invite } from "@/mocks/invites";
import { user } from "@/mocks/users";
import { Auth } from "./auth";

export const metadata: Metadata = { title: "Sign in · AutoMarketer" };

export default function AuthPage() {
  return (
    <Auth
      invite={{
        workspace: invite.workspace,
        inviter: invite.inviter,
        role: invite.role,
        email: invite.email,
        until: formatInTimeZone(invite.expiresAt, "Europe/London", "d MMM yyyy"),
      }}
      existingEmail={user.email}
    />
  );
}
