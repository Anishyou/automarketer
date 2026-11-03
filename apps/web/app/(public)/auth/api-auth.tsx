"use client";

import { useRouter } from "next/navigation";
import { AuthScreen, type AuthDemo, type AuthSubmit } from "@/components/auth/auth";
import { api } from "@/lib/api/client";

// The auth screen on the API: POST /v1/auth/login or /v1/auth/signup, which set the session cookie.
export function ApiAuth({ demo }: { demo: AuthDemo }) {
  const router = useRouter();

  const submit: AuthSubmit = async (mode, email, password) => {
    const signup = mode === "signup";
    let response: Response;
    try {
      ({ response } = await api.POST(signup ? "/v1/auth/signup" : "/v1/auth/login", {
        body: { email, password },
      }));
    } catch {
      return "error";
    }
    if (response.ok) {
      router.push(signup ? "/onboarding" : "/brands");
      return "ok";
    }
    if (response.status === 429) return { locked: Number(response.headers.get("Retry-After")) };
    if (signup && response.status === 409) return "exists";
    // The API also answers 422 to a sign-in password under 10 characters; that is a mismatch too.
    if (!signup && (response.status === 401 || response.status === 422)) return "wrong";
    return "error";
  };

  return <AuthScreen demo={demo} submit={submit} />;
}
