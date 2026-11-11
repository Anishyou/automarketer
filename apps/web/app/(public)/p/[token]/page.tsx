import type { Metadata } from "next";
import { ApiPhotoPage } from "./api-photo-page";

type Props = { params: Promise<{ token: string }> };

export const metadata: Metadata = {
  title: "Send photos · AutoMarketer",
  robots: { index: false },
};

// The public page an owner opens from the photo request link (FR-N1), on the API.
export default async function PhotoRequestPage({ params }: Props) {
  return <ApiPhotoPage token={(await params).token} />;
}
