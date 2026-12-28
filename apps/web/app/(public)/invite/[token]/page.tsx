import type { Metadata } from "next";
import { demo } from "../../auth/demo";
import { ApiInvite } from "./api-invite";

type Props = { params: Promise<{ token: string }> };

export const metadata: Metadata = {
  title: "Join a workspace · AutoMarketer",
  robots: { index: false },
};

// The public page an invited person opens from their email (FR-A5), on the API.
export default async function InvitePage({ params }: Props) {
  return <ApiInvite token={(await params).token} demo={demo} />;
}
