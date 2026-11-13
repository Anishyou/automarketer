import type { Metadata } from "next";
import { ApiSocialAccounts } from "./api-social-accounts";

export const metadata: Metadata = { title: "Social accounts · AutoMarketer" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// One brand's accounts from ?brand= (the partner returns here); anything else asks for a brand.
export default async function SocialAccountsPage({
  searchParams,
}: {
  searchParams: Promise<{ brand?: string | string[] }>;
}) {
  const { brand } = await searchParams;
  return (
    <ApiSocialAccounts brandId={typeof brand === "string" && UUID.test(brand) ? brand : null} />
  );
}
