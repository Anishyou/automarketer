import type { Metadata } from "next";
import { ApiAuth } from "./api-auth";
import { demo } from "./demo";

export const metadata: Metadata = { title: "Sign in · AutoMarketer" };

export default function AuthPage() {
  return <ApiAuth demo={demo} />;
}
