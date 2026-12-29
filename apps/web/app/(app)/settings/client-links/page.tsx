import type { Metadata } from "next";
import { ApiClientLinks } from "./api-client-links";

export const metadata: Metadata = { title: "Client links · AutoMarketer" };

export default function ClientLinksPage() {
  return <ApiClientLinks />;
}
