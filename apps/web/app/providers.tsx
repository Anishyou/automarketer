"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { isUnauthenticated } from "@/lib/api/client";

// One query client for the app. A query answered 401 unauthenticated is not retried and sends
// the user to sign in, whichever page asked.
export function Providers({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [client] = React.useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({
          onError: (error) => {
            if (isUnauthenticated(error)) router.replace("/auth");
          },
        }),
        defaultOptions: {
          queries: { retry: (failures, error) => !isUnauthenticated(error) && failures < 3 },
        },
      }),
  );
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
