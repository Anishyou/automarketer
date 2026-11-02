import type { Metadata } from "next";
import { formatInTimeZone } from "date-fns-tz";
import { brandCovers } from "@/mocks/assets";
import { brands } from "@/mocks/brands";
import { invite } from "@/mocks/invites";
import { profileVersions } from "@/mocks/profiles";
import { user } from "@/mocks/users";
import { Auth } from "./auth";

export const metadata: Metadata = { title: "Sign in · AutoMarketer" };

// The demo panel shows Nori Kitchen as it is set up: logo, colours and three owner photos.
const nori = brands[0];
const demo = {
  website: nori.website!,
  name: nori.name,
  logo: nori.logo,
  colours: profileVersions[nori.id].at(-1)!.fields.colours.value,
  posts: brandCovers(nori.id).map((p, i) => ({
    src: p.src,
    day: ["Tue 27 Oct", "Thu 29 Oct", "Sat 31 Oct"][i],
  })),
};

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
      demo={demo}
    />
  );
}
