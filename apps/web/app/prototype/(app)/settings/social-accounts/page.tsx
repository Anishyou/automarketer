import type { Metadata } from "next";
import { brands } from "@/mocks/brands";
import { connectHandles, socialAccounts } from "@/mocks/social-accounts";
import { workspaces } from "@/mocks/workspaces";
import { SocialAccountsSettings } from "./social-accounts-settings";

export const metadata: Metadata = { title: "Social accounts · AutoMarketer" };

export default function SocialAccountsPage() {
  const list = brands.map((b) => ({
    id: b.id,
    name: b.name,
    logo: b.logo,
    colour: b.colour,
    timezone: b.timezone,
    workspaceName: workspaces.find((w) => w.id === b.workspaceId)!.name,
  }));
  return (
    <SocialAccountsSettings brands={list} accounts={socialAccounts} handles={connectHandles} />
  );
}
