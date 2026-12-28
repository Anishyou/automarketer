import type { Metadata } from "next";
import { NOW } from "@/mocks/now";
import { apiKeys, newApiKeySecret, workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { PrototypeApiKeys } from "./prototype-api-keys";

export const metadata: Metadata = { title: "API keys · AutoMarketer" };

export default function ApiKeysPage() {
  return (
    <PrototypeApiKeys
      keys={apiKeys}
      secret={newApiKeySecret}
      now={NOW}
      timezone={workspaceSettings.timezone}
      me={user.name}
    />
  );
}
