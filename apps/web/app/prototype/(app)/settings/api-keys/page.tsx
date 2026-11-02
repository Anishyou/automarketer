import type { Metadata } from "next";
import { NOW } from "@/mocks/now";
import { apiKeys, newApiKeySecret, workspaceSettings } from "@/mocks/settings";
import { user } from "@/mocks/users";
import { ApiKeysSettings } from "./api-keys-settings";

export const metadata: Metadata = { title: "API keys · AutoMarketer" };

export default function ApiKeysPage() {
  return (
    <ApiKeysSettings
      keys={apiKeys}
      secret={newApiKeySecret}
      now={NOW}
      timezone={workspaceSettings.timezone}
      me={user.name}
    />
  );
}
