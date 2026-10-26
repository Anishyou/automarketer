import { socialAccounts } from "@/mocks/social-accounts";
import { SettingsFrame } from "./settings-frame";

export default function SettingsLayout({ children }: { children: React.ReactNode }) {
  const expiring = socialAccounts.some((a) => a.status === "expiring");
  return (
    <SettingsFrame notes={{ "social-accounts": expiring ? "Token expiring" : undefined }}>
      {children}
    </SettingsFrame>
  );
}
