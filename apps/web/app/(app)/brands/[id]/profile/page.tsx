import type { Metadata } from "next";
import { ApiProfile } from "./api-profile";

export const metadata: Metadata = { title: "Brand profile · AutoMarketer" };

export default async function ProfilePage({ params }: { params: Promise<{ id: string }> }) {
  return <ApiProfile brandId={(await params).id} />;
}
