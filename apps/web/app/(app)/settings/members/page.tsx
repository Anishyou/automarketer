import type { Metadata } from "next";
import { ApiMembers } from "./api-members";

export const metadata: Metadata = { title: "Members · AutoMarketer" };

export default function MembersPage() {
  return <ApiMembers />;
}
