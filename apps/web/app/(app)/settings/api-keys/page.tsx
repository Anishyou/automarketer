import type { Metadata } from "next";
import { ApiApiKeys } from "./api-api-keys";

export const metadata: Metadata = { title: "API keys · AutoMarketer" };

export default function ApiKeysPage() {
  return <ApiApiKeys />;
}
