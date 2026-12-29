import type { Metadata } from "next";
import { clientLinks } from "@/mocks/client-links";
import { NOW } from "@/mocks/now";
import { workspaceSettings } from "@/mocks/settings";
import { PrototypeClientLinks } from "./prototype-client-links";

export const metadata: Metadata = { title: "Client links · AutoMarketer" };

export default function ClientLinksPage() {
  return (
    <PrototypeClientLinks links={clientLinks} now={NOW} timezone={workspaceSettings.timezone} />
  );
}
