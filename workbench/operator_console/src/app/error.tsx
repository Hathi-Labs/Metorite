"use client";

// The last-resort screen — WS-31 console review, 2026-08-30.
//
// 🔴 **A down Console must not render Next's anonymous "Application error".**
// The reads in `read.ts` convert an UNCONFIGURED Console into the calm
// "missing" banner, but a Console that is configured and UNREACHABLE (the
// box is down, DNS broke, the port refused) throws a plain fetch TypeError —
// and before this file existed, that crashed every page to a generic screen
// with no retry and no words. This boundary is the floor under all of them.
//
// ⚠️ It deliberately does NOT print `error.message`. A server-side fetch
// error can carry hostnames and ports; the operator needs "the Console did
// not answer", and the terminal running the box has the detail.

import { useRouter } from "next/navigation";
import { startTransition } from "react";

import { Button } from "./ui/Button";
import SignIn from "./login/SignIn";

export default function ConsoleError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const router = useRouter();
  // `reset` alone draws the old answer of the server again. The page must be
  // read again too, or this button never works after the Console is back.
  const retry = () =>
    startTransition(() => {
      router.refresh();
      reset();
    });
  return (
    <SignIn title="The Console did not answer">
      <p>Try again. If you changed something, check that it was saved.</p>
      <Button kind="main" icon="refresh" onClick={retry}>
        Try again
      </Button>
    </SignIn>
  );
}
