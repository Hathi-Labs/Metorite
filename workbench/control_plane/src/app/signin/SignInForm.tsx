"use client";

import { signIn } from "next-auth/react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import type { ConfiguredProvider } from "@/authPosture";
import { Input } from "@/components/ui/Input";
import SignOutNotice from "@/components/SignOutNotice";
import { OTP_EMAIL_STORAGE_KEY, canonicalOtpIdentifier } from "@/lib/emailOtp";

import { signInErrorMessage } from "./errorCopy";
import { productName } from "@/lib/brand";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { onboardingFrameOn } from "@/lib/designRefresh";

function Form({ providers }: { providers: ConfiguredProvider[] }) {
  const searchParams = useSearchParams();
  const callbackUrl = searchParams.get("callbackUrl") ?? "/";
  const errorMessage = signInErrorMessage(searchParams.get("error"));
  // MT-1k A2: "Add another account" from the account switcher. The account
  // that was active waits in a slot, so this page offers a way back to it.
  const adding = searchParams.get("add") === "1";
  const [pending, setPending] = useState<string | null>(null);
  // CP-2d: the address the email-OTP provider sends the code to. It is USER
  // INPUT here on purpose and that is not an R11 breach — it is not trusted as
  // identity; ownership is proven by the code round-trip, and the SESSION email
  // is Auth.js's verified value (`auth.ts`'s jwt callback), never this field.
  // OB-0c (task 1340): the invite email links here with `?email=<address>`.
  // It is a prefill and nothing more, as the field above is. Cut at a length no
  // address passes, so a long value costs nothing.
  const [email, setEmail] = useState(() =>
    (searchParams.get("email") ?? "").trim().slice(0, 254),
  );

  // The error, the provider buttons and the cancel link, shared by the
  // classic card and the design refresh (AROH-8, task 4947). The markup is
  // the classic card's, unchanged.
  const body = (
    <>
      {errorMessage && (
        <div className="mt-4 rounded-md border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {errorMessage}
        </div>
      )}

      {providers.length === 0 ? (
        <p className="mt-6 text-sm text-muted-foreground">
          No sign-in provider is configured for this deployment.
        </p>
      ) : (
        <div className="mt-6 flex flex-col gap-2">
          {/* AROH-10f (task 6050): a view has one main act. In an Aroh build the
              first provider is the main act, and each other one is a second
              act. With the default brand the rank changes nothing. */}
          {providers.map((p, i) =>
            p.kind === "email" ? (
              <form
                key={p.id}
                className="flex flex-col gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  setPending(p.id);
                  // CP-2d slice 2: hand the address to `/signin/code`, which
                  // Auth.js redirects to WITHOUT it (its verify-request
                  // redirect carries only `provider` and `type`). A
                  // convenience for the prefill and nothing more — the code
                  // round-trip is what proves ownership, so a tampered or
                  // absent value costs a retype, never a wrong sign-in.
                  //
                  // ⚠️ **Canonical, not as typed** (repair of review finding
                  // P1a). `@auth/core`'s send leg normalises the address
                  // before minting the token, and the completion leg compares
                  // the two VERBATIM — after consuming the code. Stashing
                  // `Ada@Customer.Example` therefore burned the person's code
                  // and then told them it was wrong. `canonicalOtpIdentifier`
                  // mirrors that normaliser, so the value handed on is already
                  // the one the token was minted for.
                  const canonical = canonicalOtpIdentifier(email);
                  try {
                    window.sessionStorage.setItem(
                      OTP_EMAIL_STORAGE_KEY,
                      canonical,
                    );
                  } catch {
                    // Private mode / a strict storage policy. The code page
                    // shows the field instead.
                  }
                  signIn(p.id, { email: canonical, callbackUrl });
                }}
              >
                <Input
                  type="email"
                  required
                  autoComplete="email"
                  inputSize="lg"
                  // A placeholder is not a name: a screen reader needs the label.
                  aria-label="Work email"
                  placeholder="you@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={pending !== null}
                />
                <OnboardingAct
                  type="submit"
                  rank={i === 0 ? "main" : "second"}
                  loading={pending === p.id}
                  disabled={pending !== null || email.trim() === ""}
                >
                  {p.label}
                </OnboardingAct>
              </form>
            ) : (
              <OnboardingAct
                key={p.id}
                rank={i === 0 ? "main" : "second"}
                loading={pending === p.id}
                disabled={pending !== null}
                onClick={() => {
                  setPending(p.id);
                  // ⚠️ Adding: ask the provider for its account picker.
                  // Google and Microsoft otherwise sign the browser's
                  // current account straight back in, and nothing is added.
                  signIn(p.id, { callbackUrl }, adding ? { prompt: "select_account" } : undefined);
                }}
              >
                {p.label}
              </OnboardingAct>
            ),
          )}
        </div>
      )}

    </>
  );
  const cancel = (
    <>
      {adding && (
        // A full load, not a client route: the session cookie never changed,
        // and the shell should start clean in the account it returns to.
        <a href="/" className="mt-4 inline-block text-sm text-primary hover:underline">
          Cancel, and go back
        </a>
      )}

    </>
  );

  if (onboardingFrameOn()) {
    return (
      <OnboardingFrame
        full
        scene="signin"
        heading={adding ? "Add an account" : `Welcome to ${productName()}`}
        lead={adding ? "Your other accounts stay signed in." : "Sign in with your work account."}
      >
        <div className="[&>*:first-child]:mt-0">
          {body}
          {cancel}
        </div>
      </OnboardingFrame>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-10">
      <div className="w-full max-w-sm rounded-lg border border-border bg-card p-8 text-center">
        <h1 className="text-xl font-semibold">{adding ? "Add another account" : productName()}</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          {adding
            ? "Sign in with another work account. Your other accounts stay signed in."
            : "Sign in with your work account."}
        </p>

        {body}

        {cancel}

        {/* D51 / WS-35 — the join-vs-create fork, stated at the first door.
            Signing in is the SAME act for both: an invited member lands in
            their organization; anyone else lands on the explicit chooser
            (AccessGate's org-less arm), never silently in a create form. */}
        <p className="mt-6 text-xs text-muted-foreground">
          New to {productName()}? If your company already uses it, ask your admin to
          invite your email — then just sign in. Otherwise you can create a
          new organization after signing in.
        </p>
      </div>
    </div>
  );
}

export default function SignInForm({
  providers,
}: {
  providers: ConfiguredProvider[];
}) {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center p-10">
          <div className="text-muted-foreground text-sm">Loading...</div>
        </div>
      }
    >
      <Form providers={providers} />
      {/* A sign-out that had to end every account says so here. */}
      <SignOutNotice />
    </Suspense>
  );
}
