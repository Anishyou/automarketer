"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  AuthScreen,
  type AuthDemo,
  type AuthInvite,
  type AuthSubmit,
} from "@/components/auth/auth";
import { PrototypeAction, PrototypeStates } from "@/components/prototype/prototype-states";
import { Button } from "@/components/ui/button";

const LIMIT = 5; // wrong attempts in a row (FR-A2: 5 per 15 min)
const PAUSE = 15 * 60; // seconds

// The auth screen on simulated answers: any password signs in, "wrong" does not, five wrong in a
// row pause sign-in, and the fixture user's email already has an account.
export function Auth({
  invite,
  existingEmail,
  demo,
}: {
  invite: AuthInvite;
  existingEmail: string;
  demo: AuthDemo;
}) {
  const router = useRouter();
  const wrong = React.useRef(0);

  const submit: AuthSubmit = (mode, email, password) =>
    new Promise((resolve) =>
      window.setTimeout(() => {
        if (mode === "signup" && email.toLowerCase() === existingEmail) return resolve("exists");
        if (mode !== "signup" && password === "wrong") {
          wrong.current += 1;
          if (wrong.current < LIMIT) return resolve("wrong");
          wrong.current = 0;
          return resolve({ locked: PAUSE });
        }
        router.push(mode === "signup" ? "/prototype/onboarding" : "/prototype/brands");
        resolve("ok");
      }, 600),
    );

  return (
    <AuthScreen
      demo={demo}
      submit={submit}
      invite={invite}
      // The prototype's way out of the 15-minute pause.
      lockAction={(unlock) => (
        <Button type="button" variant="ghost" size="sm" onClick={unlock}>
          Reset attempts
        </Button>
      )}
    >
      {(openInvite) => (
        <PrototypeStates hint='Any password signs in. Use "wrong" to see the error; five in a row show the limit.'>
          <PrototypeAction onClick={openInvite}>Open sample invite</PrototypeAction>
        </PrototypeStates>
      )}
    </AuthScreen>
  );
}
