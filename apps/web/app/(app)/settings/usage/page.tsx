import type { Metadata } from "next";
import { ApiUsage } from "./api-usage";

export const metadata: Metadata = { title: "Usage · AutoMarketer" };

export default function UsagePage() {
  return <ApiUsage />;
}
