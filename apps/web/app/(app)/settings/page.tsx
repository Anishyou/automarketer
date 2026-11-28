import type { Metadata } from "next";
import { SettingsIndex } from "./settings-index";

export const metadata: Metadata = { title: "Settings · AutoMarketer" };

export default function SettingsPage() {
  return <SettingsIndex />;
}
