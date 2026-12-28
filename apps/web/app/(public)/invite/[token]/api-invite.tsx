"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { format } from "date-fns";
import { AuthScreen, type AuthDemo, type AuthSubmit } from "@/components/auth/auth";
import { ThemeMenu } from "@/components/shell/theme-menu";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, retryUnlessFinal } from "@/lib/api/client";

// An invite link on the API (FR-A5): GET /v1/invite-links/{token}, then accept, which signs in, or
// decline. Someone new chooses a password; someone with an account gives theirs.
export function ApiInvite({ token, demo }: { token: string; demo: AuthDemo }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { show: toast } = useToast();
  const [declined, setDeclined] = React.useState(false);
  const path = { params: { path: { token } } };
  const invite = useQuery({
    queryKey: ["invite", token],
    retry: retryUnlessFinal,
    staleTime: Infinity,
    refetchOnReconnect: false,
    queryFn: async () => {
      const { data, error, response } = await api.GET("/v1/invite-links/{token}", path);
      if (!data) throw new ApiError(response.status, error);
      return data;
    },
  });

  const submit: AuthSubmit = async (_, __, password) => {
    let response: Response;
    try {
      ({ response } = await api.POST("/v1/invite-links/{token}/accept", {
        ...path,
        body: { password },
      }));
    } catch {
      return "error";
    }
    if (response.ok) {
      // Whoever was signed in before is not now.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "invite" });
      router.push("/brands");
      return "ok";
    }
    if (response.status === 429) return { locked: Number(response.headers.get("Retry-After")) };
    // A password under 10 characters (422) can't be an account's.
    if (response.status === 401 || response.status === 422) return "wrong";
    // The invite ended, or its address signed up meanwhile: show what it is now.
    if ([404, 409, 410].includes(response.status)) await invite.refetch();
    return "error";
  };

  const decline = async () => {
    try {
      const { response } = await api.POST("/v1/invite-links/{token}/decline", path);
      if (response.ok) return setDeclined(true);
      if (response.status === 404 || response.status === 410) return void (await invite.refetch());
    } catch {}
    toast({
      variant: "error",
      title: "Couldn't decline the invite",
      description: "Check your connection and try again.",
    });
  };

  if (declined)
    return <Notice title="Invite declined" text="You won't join, and the link no longer works." />;
  // A refetch that finds the invite gone counts, though the first answer is still cached.
  const status = invite.error instanceof ApiError ? invite.error.status : null;
  if (status === 410)
    return (
      <Notice title="This invite has expired" text="Ask for a new one: invites work 7 days." />
    );
  if (status === 404)
    return (
      <Notice
        title="This link doesn't work"
        text="It may have been used, cancelled or replaced by a newer invite. Check you opened the whole link from the latest email."
      />
    );
  if (invite.isError && !invite.data)
    return (
      <Notice
        title="Couldn't reach AutoMarketer"
        text="Check your connection and try again."
        action={
          <Button size="lg" onClick={() => void invite.refetch()}>
            Try again
          </Button>
        }
      />
    );
  if (!invite.data)
    return (
      <div aria-busy="true" className="min-h-dvh">
        <span className="sr-only">Loading</span>
      </div>
    );
  const { workspace_name, inviter, role, email, expires_at, has_account } = invite.data;
  return (
    <AuthScreen
      demo={demo}
      submit={submit}
      invite={{
        workspace: workspace_name,
        inviter: inviter ?? "A teammate",
        role,
        email,
        until: format(new Date(expires_at), "d MMM yyyy"),
        newAccount: !has_account,
      }}
      onDecline={decline}
    />
  );
}

function Notice({
  title,
  text,
  action = (
    <Button size="lg" asChild>
      <Link href="/auth">Go to sign in</Link>
    </Button>
  ),
}: {
  title: string;
  text: string;
  action?: React.ReactNode;
}) {
  const heading = React.useRef<HTMLHeadingElement>(null);
  React.useEffect(() => heading.current?.focus(), []);
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex h-14 items-center justify-between px-4 lg:px-8">
        <span className="font-display text-body font-semibold">AutoMarketer</span>
        <ThemeMenu />
      </header>
      <main className="mx-auto flex w-full max-w-lg flex-col items-start gap-4 px-4 py-12">
        <h1 ref={heading} tabIndex={-1} className="text-display focus:outline-none">
          {title}
        </h1>
        <p className="text-body text-muted-foreground">{text}</p>
        {action}
      </main>
    </div>
  );
}
