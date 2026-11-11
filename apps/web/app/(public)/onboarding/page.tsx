import type { Metadata } from "next";
import { ApiOnboarding } from "./api-onboarding";

export const metadata: Metadata = { title: "Set up your brand · AutoMarketer" };

// The onboarding wizard on the API, in the public frame (no shell); it checks the session itself.
export default function OnboardingPage() {
  return <ApiOnboarding />;
}
