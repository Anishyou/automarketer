import { Toaster } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";

// Public prototype pages (auth, onboarding, the photo request page) sit outside the app shell;
// they only need the providers the shell would otherwise mount.
export default function PrototypePublicLayout({ children }: { children: React.ReactNode }) {
  return (
    <TooltipProvider>
      <Toaster>{children}</Toaster>
    </TooltipProvider>
  );
}
