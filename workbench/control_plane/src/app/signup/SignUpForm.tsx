"use client";

import { signIn, signOut, useSession } from "next-auth/react";
import { useRef, useState } from "react";

import type { ConfiguredProvider } from "@/authPosture";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { forgetThisDevice } from "@/lib/push";
import { clearOutbox } from "@/lib/chatOutbox";
import { Input } from "@/components/ui/Input";
import { RESERVED_LABELS, SLUG_RE, suggestSlug } from "@/lib/subdomain";

import { signInErrorMessage } from "../signin/errorCopy";
import { productName } from "@/lib/brand";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { ProviderButtons } from "@/components/onboarding/ProviderButtons";
import { DESIGN_REFRESH, onboardingFrameOn } from "@/lib/designRefresh";
import { markModeAsked, saveModeChoice } from "@/lib/theme/storage";
import type { ThemeMode } from "@/lib/theme/types";

/**
 * Task 6341 (founder decision, 2026-12-15): the form asks ONE thing, the
 * company name. The registered state, the GSTIN and the team size left this
 * step, so they are optional at signup. No step collects them yet. A
 * follow-up task collects the state and the GSTIN before the first invoice.
 * The gateway (`signup.py`) takes all three as optional, and a body with no team size gets
 * the gateway setting `signup_default_core_seats`, so invited colleagues are
 * not refused at a cap of one seat.
 */

/**
 * The slug vocabulary — **both halves imported, neither mirrored** (repair round
 * 1, 2026-08-24). `@/lib/subdomain` owns the shape (`SLUG_RE`) *and* the
 * reserved set (`RESERVED_LABELS`, owner ruling B7); `proxy.ts`'s host parser
 * reads the same two, and `tests/unit/test_subdomain_host_vocabulary.py` pins
 * them to `signup.py`'s Python twins.
 *
 * ⚠️ This file used to re-declare `SLUG_RE` as a hand-copied literal. It was
 * byte-identical on the day it was written, which is the only day a copy ever
 * is — `workbench/control_plane/AGENTS.md` rule 5's reason: *a mirror goes stale
 * and then lies.* Both imports are advisory UX; `signup.py`'s
 * `InvalidSlug`/`ReservedSlug` refusals are the fence.
 */
const RESERVED = new Set<string>(RESERVED_LABELS);

/**
 * The onboarding stepper — narration, not navigation (owner directive
 * 2026-08-24). The steps are already REAL: email verification happens at
 * sign-in (Google attests it, or the OTP round-trip proves it) before this
 * page is reachable, and step 3 is the post-create redirect with the
 * WelcomeDialog. What was missing was the page SAYING so — a founder landing
 * here had no way to know their email was already verified or what happens
 * after the button.
 */
/** The AlreadyMember refusal, with the address and the organization named. */
export function alreadyMemberMessage(email: string | null, orgName: string | null): string {
  const who = email ? `The email ${email}` : "This email address";
  const where = orgName ? `the organization ${orgName}` : "another organization";
  return (
    `${who} is already linked to ${where}. One email address can belong to ` +
    "only one organization. To create a new organization, use a different " +
    "email. To use the existing one, sign in."
  );
}

/** The refusals that name the address, so the form opens the address field. */
const SLUG_CODES = new Set(["SlugTaken", "ReservedSlug", "InvalidSlug", "MissingSlug"]);

/** The SlugTaken refusal, with the address named (task 6341). */
export function slugTakenMessage(slug: string): string {
  return slug
    ? `Another company already uses the address ${slug}. Choose another one below.`
    : "Another company already uses that address. Choose another one below.";
}

/**
 * "Use a different email": sign out and come back to /signup. WS-66 PN-1:
 * first forget this device's push subscription, while the session still
 * names this account. It never throws and gives up after a few seconds.
 */
function signOutForAnotherEmail(): void {
  clearOutbox(); // HRD-17b
  void forgetThisDevice().then(() => signOut({ callbackUrl: "/signup" }));
}

function Stepper({ email }: { email: string | null }) {
  const steps: { label: string; sub: string | null; state: "done" | "current" | "next" }[] = [
    { label: "Verify your email", sub: email, state: "done" },
    { label: "Your company", sub: null, state: "current" },
    { label: `Start using ${productName()}`, sub: null, state: "next" },
  ];
  return (
    <ol className="mb-6 flex items-start justify-center gap-0">
      {steps.map((s, i) => (
        <li key={s.label} className="flex flex-1 flex-col items-center text-center">
          <div className="flex w-full items-center">
            <div
              className={`h-px flex-1 ${i === 0 ? "bg-transparent" : "bg-border"}`}
            />
            <div
              className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                s.state === "done"
                  ? "bg-primary text-primary-foreground"
                  : s.state === "current"
                    ? "border-2 border-primary text-primary"
                    : "border border-border text-muted-foreground"
              }`}
            >
              {s.state === "done" ? "✓" : i + 1}
            </div>
            <div
              className={`h-px flex-1 ${i === steps.length - 1 ? "bg-transparent" : "bg-border"}`}
            />
          </div>
          <div
            className={`mt-2 text-xs font-medium ${
              s.state === "next" ? "text-muted-foreground" : "text-foreground"
            }`}
          >
            {s.label}
          </div>
          {s.sub && (
            <div className="mt-0.5 max-w-[12rem] truncate text-xs text-muted-foreground">
              {s.sub}
            </div>
          )}
        </li>
      ))}
    </ol>
  );
}

export default function SignUpForm({
  providers,
}: {
  providers: ConfiguredProvider[];
}) {
  const { data: session } = useSession();
  // The refresh frame (AROH-8), or the Aroh look of it (AROH-10f, task 6050).
  const frame = onboardingFrameOn();
  const [displayName, setDisplayName] = useState("");
  const [slug, setSlug] = useState("");
  // The address follows the company name until the founder edits it by hand —
  // clearing the field hands it back to the suggestion (owner feedback
  // 2026-08-24: the empty field made people guess what an "address" is).
  const [slugTouched, setSlugTouched] = useState(false);
  // The address is one quiet line under the name. "Change" opens the field,
  // and so does an address that the name cannot make (task 6341).
  const [editingSlug, setEditingSlug] = useState(false);
  // Task 6341: the form validates on submit, so the main act stays in full
  // colour. An empty name shows its error under the field, and the focus
  // moves to the field that needs the fix.
  const [nameMissing, setNameMissing] = useState(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const slugRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  // The refusal that means "this address already has an organization". The
  // box then carries the way out itself (owner request, 2026-10-09).
  const [wrongAddress, setWrongAddress] = useState(false);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [pending, setPending] = useState(false);
  const [providerPending, setProviderPending] = useState<string | null>(null);

  const trimmedSlug = slug.trim();
  const slugShapeOk = SLUG_RE.test(trimmedSlug);
  const slugReserved = RESERVED.has(trimmedSlug.toLowerCase());
  const slugOk = slugShapeOk && !slugReserved;
  const nameGiven = displayName.trim() !== "";
  // A name such as "Admin", or one with no Latin letters, makes an address
  // that cannot be used. Then the field opens by itself, with the reason.
  const showSlugField = editingSlug || (nameGiven && !slugOk);
  const canSubmit = nameGiven && slugOk && !pending;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (pending) return;
    if (!canSubmit) {
      // No name: say so under the field. A name that makes no usable address
      // has opened the address field, with its reason, so the focus goes there.
      if (!nameGiven) {
        setNameMissing(true);
        nameRef.current?.focus();
      } else {
        setEditingSlug(true);
        slugRef.current?.focus();
      }
      return;
    }
    setError(null);
    setWrongAddress(false);
    setPending(true);
    try {
      // POSTs to the NEXT hop, never the gateway directly: the gateway's
      // provision route is BFF-internal and session-email-only, so the hop is
      // what attaches the acting identity. The body carries only the name and
      // the address — the owner is the session email, added server-side (R11).
      // No team size: the gateway grants its `signup_default_core_seats`.
      const res = await fetch("/api/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          slug: trimmedSlug,
          display_name: displayName.trim(),
        }),
      });

      // No session behind the form (e.g. reached directly) — the hop answers
      // 401. Offer the configured providers to sign in first, then return here.
      if (res.status === 401) {
        setNeedsSignIn(true);
        return;
      }

      const data: { admit?: boolean; code?: string | null; org_name?: string | null } =
        await res.json().catch(() => ({}));

      if (res.ok && data.admit) {
        // Owner on both planes; the tenant `app_user` admits them into the app
        // even while the resolve flag is off (the flow works dark). A full
        // navigation re-runs the auth path against the freshly created org.
        // `?welcome=new-org` arms the one-time WelcomeDialog — step 3 of the
        // onboarding narration ("you're in; here's where you add your team").
        // THEME-1: the form no longer asks "Light or dark?" (task 6341, the
        // form asks one thing). The founder keeps the mode that this page
        // shows, and the marker records it as the answer. So the question
        // dialog never opens over the welcome, and a sign-out does not lose
        // the answer. The member changes it later in Settings.
        // The first screen then paints it (`boot.ts`, `scope.ts`).
        // Only with the refresh flag: `ThemeProvider` and `boot.ts` read the
        // answer only then. The Aroh frame alone does not switch it on.
        if (DESIGN_REFRESH) {
          const email = session?.user?.email ?? null;
          const mode: ThemeMode = document.documentElement.classList.contains("dark") ? "dark" : "light";
          saveModeChoice(email, mode);
          markModeAsked(email, mode);
        }
        window.location.assign("/?welcome=new-org");
        return;
      }

      // A 200 outcome refusal or a 4xx/5xx shape error — both carry a `code`,
      // rendered through the ONE errorCopy seam (SignupDisabled / AlreadyMember
      // / SlugTaken and the reused ConsoleUnavailable).
      // 🔴 Owner request, 2026-09-26: say WHICH address and WHICH organization.
      // The generic line left the owner retrying an address that already owned
      // Hathi Labs LLP. `org_name` is the caller's OWN organization, read from
      // their session email server-side, so naming it discloses nothing.
      if (data.code === "AlreadyMember") {
        setError(alreadyMemberMessage(session?.user?.email ?? null, data.org_name ?? null));
        setWrongAddress(true);
        return;
      }
      // An address refusal opens the address field, so the fix is in reach.
      if (typeof data.code === "string" && SLUG_CODES.has(data.code)) setEditingSlug(true);
      if (data.code === "SlugTaken") {
        setError(slugTakenMessage(trimmedSlug));
        return;
      }
      setError(
        signInErrorMessage(
          typeof data.code === "string" ? data.code : "ConsoleUnavailable",
        ),
      );
    } catch {
      setError(signInErrorMessage("ConsoleUnavailable"));
    } finally {
      setPending(false);
    }
  }

  // The card's content after its heading, shared by the classic page and the
  // design refresh (AROH-8, task 4947). The markup is the classic card's.
  const body = (
    <>
      {/* 🔴 WHICH ADDRESS OWNS IT, inside the card, before the form.
          Measured 2026-09-26: the owner was signed in with the address that
          already owns Hathi Labs LLP, meant to create a second organization
          with another one, and had no control here to change it. The fix of
          that day was a small ghost link ABOVE the card, between the stepper
          and the form, and people still missed it (owner, 2026-10-09). The
          eye goes to the card and the form, so the address and the way to
          change it are now there, as a question the member answers before
          they type a company name. Sign out and land back on this page. */}
      {session?.user?.email && (
        // Stacked, not side by side: on a phone a row squeezed the address
        // to "v.." (measured 2026-10-09). The button takes the full width,
        // so nobody reads past it.
        <div
          data-testid="signup-address"
          className="mt-5 flex flex-col gap-3 rounded-md border border-primary/30 bg-primary/5 px-4 py-3"
        >
          <div className="flex min-w-0 items-center gap-3">
            <Icon name="UserRound" size={18} className="shrink-0 text-primary" />
            <div className="min-w-0">
              <div className="text-xs text-muted-foreground">Owner of the new organization</div>
              <div className="truncate text-sm font-medium text-foreground">{session.user.email}</div>
            </div>
          </div>
          <Button
            variant="secondary"
            size="sm"
            icon="RefreshCw"
            onClick={signOutForAnotherEmail}
            className="w-full justify-center"
          >
            {/* The label in full ink: the variant's own muted text read as
                disabled next to the address (measured 2026-10-09). */}
            <span className="font-medium text-foreground">Not you? Use a different email</span>
          </Button>
        </div>
      )}
      {/* D51 / WS-35 — the fork made explicit at the door. This page CREATES
          an organization; a person whose company already uses Metorite must
          not end up here thinking it is how you join one. */}
      {/* AROH-8 (task 4947): the refresh keeps this warning one step back,
          on the no-organization page, so the form stays short. */}
      {!frame && (
        <div className="mt-4 rounded-md border border-border bg-secondary px-4 py-3 text-sm text-muted-foreground">
          Does your company already use {productName()}? Don&apos;t create a
          duplicate — ask your organization&apos;s admin to invite your email
          address, then simply sign in.
        </div>
      )}

      {error && (
        <div className="mt-4 rounded-md border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {error}
          {/* The mistake and its way out in one place: the member who used
              the address of an organization they already have changes it
              here, with no hunt for the control above. */}
          {wrongAddress && (
            <div className="mt-3">
              <Button
                variant="secondary"
                size="sm"
                icon="RefreshCw"
                onClick={signOutForAnotherEmail}
              >
                <span className="font-medium text-foreground">Use a different email</span>
              </Button>
            </div>
          )}
        </div>
      )}

      {needsSignIn ? (
        <div className="mt-6 flex flex-col gap-3">
          <p className="text-sm text-muted-foreground">
            Sign in with your work account to create an organization.
          </p>
          {providers.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No sign-in provider is configured for this deployment.
            </p>
          ) : (
            // Task 6341: the same provider buttons as sign-in, of equal weight.
            <ProviderButtons
              providers={providers.filter((p) => p.kind !== "email")}
              pending={providerPending}
              onPick={(id) => {
                setProviderPending(id);
                signIn(id, { callbackUrl: "/signup" });
              }}
            />
          )}
        </div>
      ) : (
        <form className="mt-6 flex flex-col gap-6" onSubmit={onSubmit}>
          <label className="flex flex-col gap-2 text-left">
            <span className="text-sm font-medium text-foreground">
              What is your company called?
            </span>
            <Input
              ref={nameRef}
              inputSize="lg"
              value={displayName}
              onChange={(e) => {
                setDisplayName(e.target.value);
                if (e.target.value.trim() !== "") setNameMissing(false);
                if (!slugTouched) setSlug(suggestSlug(e.target.value));
              }}
              placeholder="e.g. Kaveri Engineering Works"
              autoComplete="organization"
              aria-invalid={nameMissing || undefined}
              aria-describedby={nameMissing ? "signup-name-error" : undefined}
            />
            {nameMissing && (
              <span id="signup-name-error" className="text-xs text-destructive">
                Type the name of your company.
              </span>
            )}
          </label>

          {/* The web address, made from the name. One quiet line, and the
              field opens only on "Change" or when the address cannot be used. */}
          {!showSlugField && trimmedSlug !== "" && (
            <div
              data-testid="signup-slug-line"
              className="-mt-3 flex min-w-0 items-center gap-1.5 text-left text-xs text-muted-foreground"
            >
              <span className="min-w-0 truncate">
                Your address: <span className="font-medium text-foreground">{trimmedSlug}</span>
              </span>
              <span aria-hidden="true">·</span>
              <Button
                type="button"
                variant="text"
                size="none"
                className="shrink-0 text-xs font-medium text-primary"
                onClick={() => setEditingSlug(true)}
              >
                Change
              </Button>
            </div>
          )}

          {showSlugField && (
            <label className="flex flex-col gap-1 text-left">
              <span className="text-xs font-medium text-muted-foreground">
                Your address
              </span>
              <Input
                ref={slugRef}
                inputSize="lg"
                icon="Globe"
                value={slug}
                onChange={(e) => {
                  setSlug(e.target.value);
                  // Typing marks the field hand-edited; emptying it un-marks,
                  // so the suggestion resumes rather than leaving a hole.
                  setSlugTouched(e.target.value !== "");
                  // A field that opened by itself stays open while typed in.
                  setEditingSlug(true);
                }}
                placeholder="kaveri-engineering-works"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
              />
              {trimmedSlug === "" && nameGiven && (
                <span className="text-xs text-destructive">
                  Choose an address for your company.
                </span>
              )}
              {trimmedSlug !== "" && !slugShapeOk && (
                <span className="text-xs text-destructive">
                  Use only lowercase letters, numbers and hyphens. Do not start
                  or end with a hyphen.
                </span>
              )}
              {trimmedSlug !== "" && slugShapeOk && slugReserved && (
                // A reserved label is well-formed, so the shape message above
                // would be a lie. Two causes, two sentences — the same split
                // the route makes between `InvalidSlug` and `ReservedSlug`.
                <span className="text-xs text-destructive">
                  That address is reserved. Choose another one.
                </span>
              )}
              {slugOk && (
                <span className="text-xs text-muted-foreground">
                  Your company&apos;s short, permanent ID on {productName()}.
                </span>
              )}
            </label>
          )}

          <div className="flex flex-col gap-3">
            {/* Never disabled before a submit: a grey act reads as broken.
                The submit checks the name and the address (task 6341). */}
            <OnboardingAct type="submit" loading={pending}>
              Create my company
            </OnboardingAct>
            <p className="text-pretty text-left text-xs leading-relaxed text-muted-foreground">
              Next: you land in your new workspace, ready to invite your team.
            </p>
          </div>
        </form>
      )}
    </>
  );

  if (frame) {
    return (
      <OnboardingFrame
        full
        scene="setup"
        heading="Create your company"
        lead="You will be its owner."
      >
        <div className="[&>*:first-child]:mt-0">{body}</div>
      </OnboardingFrame>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-10">
      <div className="w-full max-w-md">
        <Stepper email={session?.user?.email ?? null} />
        <div className="rounded-lg border border-border bg-card p-8">
        <h1 className="text-center text-xl font-semibold">
          Create your company
        </h1>
        <p className="mt-2 text-center text-sm text-muted-foreground">
          A brand-new workspace on {productName()}, with you as its owner.
        </p>
        {body}
        </div>
      </div>
    </div>
  );
}
