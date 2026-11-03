import type { Metadata } from "next";
import { brandCovers } from "@/mocks/assets";
import { brands } from "@/mocks/brands";
import { profileVersions } from "@/mocks/profiles";
import { ApiAuth } from "./api-auth";

export const metadata: Metadata = { title: "Sign in · AutoMarketer" };

// The demo panel is a static illustration: Nori Kitchen as it is set up in the prototype.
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
  return <ApiAuth demo={demo} />;
}
