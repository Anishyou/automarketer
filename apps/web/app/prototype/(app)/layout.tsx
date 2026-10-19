import { AppShell } from "@/components/shell/app-shell";
import { brands } from "@/mocks/brands";
import { user } from "@/mocks/users";
import { workspaces } from "@/mocks/workspaces";

// Every prototype screen inside this group gets the app shell. Public pages sit outside it.
export default function PrototypeAppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell user={user} workspaces={workspaces} brands={brands} basePath="/prototype">
      {children}
    </AppShell>
  );
}
