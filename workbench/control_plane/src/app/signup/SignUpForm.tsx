"use client";

import { signIn, signOut, useSession } from "next-auth/react";
import { useState } from "react";

import type { ConfiguredProvider } from "@/authPosture";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { forgetThisDevice } from "@/lib/push";
import { clearOutbox } from "@/lib/chatOutbox";
import { Input, Select } from "@/components/ui/Input";
import { RESERVED_LABELS, SLUG_RE, suggestSlug } from "@/lib/subdomain";

import { signInErrorMessage } from "../signin/errorCopy";
import { productName } from "@/lib/brand";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { DESIGN_REFRESH, onboardingFrameOn } from "@/lib/designRefresh";
import { MODE_QUESTION, ModeTiles, modeQuestionLead } from "@/components/onboarding/ModeQuestion";
import { markModeAsked, saveModeChoice } from "@/lib/theme/storage";
import type { ThemeMode } from "@/lib/theme/types";

/**
 * India's GST-registered states and union territories, keyed by the two-letter
 * code the Console org row stores as `billing_state` (slice 2's fixtures use
 * `"KA"`).
 *
 * AGENT-PROPOSED DEFAULT (D16/D17 — the owner may overrule the exact codes and
 * list): the gateway (`signup.py`) is the fence for the value; this Select is
 * only the affordance, so a two-letter code is the pragmatic wire form. Kept a
 * plain data table, not chrome — no colour, no theme decision.
 */
const REGISTERED_STATES: readonly { code: string; name: string }[] = [
  { code: "AN", name: "Andaman and Nicobar Islands" },
  { code: "AP", name: "Andhra Pradesh" },
  { code: "AR", name: "Arunachal Pradesh" },
  { code: "AS", name: "Assam" },
  { code: "BR", name: "Bihar" },
  { code: "CH", name: "Chandigarh" },
  { code: "CT", name: "Chhattisgarh" },
  { code: "DN", name: "Dadra and Nagar Haveli and Daman and Diu" },
  { code: "DL", name: "Delhi" },
  { code: "GA", name: "Goa" },
  { code: "GJ", name: "Gujarat" },
  { code: "HR", name: "Haryana" },
  { code: "HP", name: "Himachal Pradesh" },
  { code: "JK", name: "Jammu and Kashmir" },
  { code: "JH", name: "Jharkhand" },
  { code: "KA", name: "Karnataka" },
  { code: "KL", name: "Kerala" },
  { code: "LA", name: "Ladakh" },
  { code: "LD", name: "Lakshadweep" },
  { code: "MP", name: "Madhya Pradesh" },
  { code: "MH", name: "Maharashtra" },
  { code: "MN", name: "Manipur" },
  { code: "ML", name: "Meghalaya" },
  { code: "MZ", name: "Mizoram" },
  { code: "NL", name: "Nagaland" },
  { code: "OD", name: "Odisha" },
  { code: "PY", name: "Puducherry" },
  { code: "PB", name: "Punjab" },
  { code: "RJ", name: "Rajasthan" },
  { code: "SK", name: "Sikkim" },
  { code: "TN", name: "Tamil Nadu" },
  { code: "TG", name: "Telangana" },
  { code: "TR", name: "Tripura" },
  { code: "UP", name: "Uttar Pradesh" },
  { code: "UK", name: "Uttarakhand" },
  { code: "WB", name: "West Bengal" },
];

// Client-side MIRROR of the gateway's GSTIN shape (advisory UX only —
// `signup.py`'s `_GSTIN_RE` is the real fence). Kept byte-identical so a typo is
// caught before the round-trip, never to REPLACE the server check.
const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

/**
 * The upper bound on the team size this form will submit.
 *
 * ⚠️ A MIRROR of `gateway/routes/signup.py`'s `MAX_TEAM_SIZE`, which is the
 * fence. Kept here only so the field can refuse before the round trip, exactly
 * as `GSTIN_RE` above mirrors `_GSTIN_RE`. Every Core seat granted at signup is
 * a free trial seat, so the bound is an abuse limit rather than a product
 * limit — a larger team is a sales conversation, and an operator can raise the
 * count at activation.
 *
 * OWNER-RULED 2026-09-15: ten.
 */
const MAX_TEAM_SIZE = 10;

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
  const [state, setState] = useState("");
  const [gstin, setGstin] = useState("");
  // How many people will use Metorite — the Core seats the new organization is
  // born with. It exists because the answer used to be ONE, silently: the
  // Console's default, which this flow never overrode. The founder took that
  // seat, the WelcomeDialog told them to invite their team, and the first
  // colleague's sign-in was refused at the cap with "ask your admin for an
  // invite" — to the admin who had just invited them. Defaults to 1, so a solo
  // founder is charged for nothing they did not ask for.
  const [teamSize, setTeamSize] = useState("1");
  // THEME-1 (task 4966): the answer to "Light or dark?". Light is preselected.
  // It saves only when the organization is made, so a refusal saves nothing.
  const [mode, setMode] = useState<ThemeMode>("light");
  const [error, setError] = useState<string | null>(null);
  // The refusal that means "this address already has an organization". The
  // box then carries the way out itself (owner request, 2026-10-09).
  const [wrongAddress, setWrongAddress] = useState(false);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [pending, setPending] = useState(false);
  const [providerPending, setProviderPending] = useState<string | null>(null);

  const trimmedSlug = slug.trim();
  const trimmedGstin = gstin.trim().toUpperCase();
  const slugShapeOk = SLUG_RE.test(trimmedSlug);
  const slugReserved = RESERVED.has(trimmedSlug.toLowerCase());
  const slugOk = slugShapeOk && !slugReserved;
  const gstinOk = trimmedGstin === "" || GSTIN_RE.test(trimmedGstin);
  // Advisory UX only — `signup.py`'s `_team_size` is the fence, and it owns the
  // bound. Mirrored here so a typo is caught before the round trip.
  const teamSizeOk =
    /^[0-9]+$/.test(teamSize.trim()) &&
    Number(teamSize.trim()) >= 1 &&
    Number(teamSize.trim()) <= MAX_TEAM_SIZE;
  const canSubmit =
    displayName.trim() !== "" &&
    slugOk &&
    state !== "" &&
    gstinOk &&
    teamSizeOk &&
    !pending;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setWrongAddress(false);
    setPending(true);
    try {
      // POSTs to the NEXT hop, never the gateway directly: the gateway's
      // provision route is BFF-internal and session-email-only, so the hop is
      // what attaches the acting identity. The body carries only these five
      // fields — the owner is the session email, added server-side (R11).
      const res = await fetch("/api/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          slug: trimmedSlug,
          display_name: displayName.trim(),
          registered_state: state,
          gstin: trimmedGstin,
          // A NUMBER on the wire, not the input's string: the gateway accepts
          // both, and sending the typed value keeps the contract obvious.
          team_size: Number(teamSize.trim()),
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
        // THEME-1: keep the answer for the first bind of THIS email, and
        // record the answer in the marker, so the dialog never asks again
        // and a sign-out does not lose the answer.
        // The first screen then paints it (`boot.ts`, `scope.ts`).
        // Only with the refresh flag: `ThemeProvider` and `boot.ts` read the
        // answer only then. The Aroh frame alone does not switch it on.
        if (DESIGN_REFRESH) {
          const email = session?.user?.email ?? null;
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
        <div className="mt-6 flex flex-col gap-2">
          <p className="text-center text-sm text-muted-foreground">
            Sign in with your work account to create an organization.
          </p>
          {providers.length === 0 ? (
            <p className="text-center text-sm text-muted-foreground">
              No sign-in provider is configured for this deployment.
            </p>
          ) : (
            providers.map((p, i) => (
              <OnboardingAct
                key={p.id}
                rank={i === 0 ? "main" : "second"}
                loading={providerPending === p.id}
                disabled={providerPending !== null}
                onClick={() => {
                  setProviderPending(p.id);
                  signIn(p.id, { callbackUrl: "/signup" });
                }}
              >
                {p.label}
              </OnboardingAct>
            ))
          )}
        </div>
      ) : (
        <form className="mt-6 flex flex-col gap-4" onSubmit={onSubmit}>
          <label className="flex flex-col gap-1 text-left">
            <span className="text-xs font-medium text-muted-foreground">
              Organization name
            </span>
            <Input
              inputSize="lg"
              value={displayName}
              onChange={(e) => {
                setDisplayName(e.target.value);
                if (!slugTouched) setSlug(suggestSlug(e.target.value));
              }}
              placeholder="Acme Inc"
              autoComplete="organization"
            />
          </label>

          <label className="flex flex-col gap-1 text-left">
            <span className="text-xs font-medium text-muted-foreground">
              Workspace address
            </span>
            <Input
              inputSize="lg"
              icon="Globe"
              value={slug}
              onChange={(e) => {
                setSlug(e.target.value);
                // Typing marks the field hand-edited; emptying it un-marks,
                // so the suggestion resumes rather than leaving a hole.
                setSlugTouched(e.target.value !== "");
              }}
              placeholder="acme"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
            />
            {trimmedSlug !== "" && !slugShapeOk && (
              <span className="text-xs text-destructive">
                Lowercase letters, numbers and hyphens only — no leading or
                trailing hyphen, up to 63 characters.
              </span>
            )}
            {trimmedSlug !== "" && slugShapeOk && slugReserved && (
              // A reserved label is well-formed, so the shape message above
              // would be a lie. Two causes, two sentences — the same split
              // the route makes between `InvalidSlug` and `ReservedSlug`.
              <span className="text-xs text-destructive">
                That address is reserved. Please choose a different one.
              </span>
            )}
            {(trimmedSlug === "" || slugOk) && (
              // The standing explanation, not an error: this field used to
              // sit silent until you typed something invalid, and a single
              // typed letter is valid — so nothing ever told the founder
              // what an "address" is (owner feedback, 2026-08-24).
              <span className="text-xs text-muted-foreground">
                {frame ? (
                  // AROH-8 (task 4947): the refresh keeps one short line.
                  <>Your permanent ID, such as <span className="font-medium">acme</span>.</>
                ) : (
                  <>
                    Your organization&apos;s short, permanent ID on {productName()} —
                    filled in from your company name, e.g.{" "}
                    <span className="font-medium">acme</span> for Acme Inc.
                  </>
                )}
              </span>
            )}
          </label>

          <label className="flex flex-col gap-1 text-left">
            <span className="text-xs font-medium text-muted-foreground">
              Registered state
            </span>
            <Select
              inputSize="lg"
              value={state}
              onChange={(e) => setState(e.target.value)}
              required
            >
              <option value="" disabled>
                Select a state…
              </option>
              {REGISTERED_STATES.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                </option>
              ))}
            </Select>
          </label>

          <label className="flex flex-col gap-1 text-left">
            <span className="text-xs font-medium text-muted-foreground">
              How many people will use {productName()}?
            </span>
            <Input
              inputSize="lg"
              type="number"
              min={1}
              max={MAX_TEAM_SIZE}
              value={teamSize}
              onChange={(e) => setTeamSize(e.target.value)}
              autoComplete="off"
            />
            {teamSize.trim() !== "" && !teamSizeOk ? (
              <span className="text-xs text-destructive">
                Enter a whole number between 1 and {MAX_TEAM_SIZE}.
              </span>
            ) : (
              // The standing explanation. It has to say that inviting people
              // LATER is fine, or the founder reads the field as a permanent
              // commitment and picks a number to be safe.
              <span className="text-xs text-muted-foreground">
                {frame
                  ? "You can change this later."
                  : "Sets how many seats your workspace starts with, you included. You can change this later from Settings."}
              </span>
            )}
          </label>

          <label className="flex flex-col gap-1 text-left">
            <span className="text-xs font-medium text-muted-foreground">
              GSTIN <span className="opacity-70">(optional)</span>
            </span>
            <Input
              inputSize="lg"
              value={gstin}
              onChange={(e) => setGstin(e.target.value)}
              placeholder="27AAPFU0939F1ZV"
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
            />
            {trimmedGstin !== "" && !gstinOk && (
              <span className="text-xs text-destructive">
                That GSTIN does not look valid.
              </span>
            )}
          </label>

          {/* THEME-1 (task 4966): the colour mode, with the design refresh
              only. The first screen after this page uses the answer. With
              the default brand this page stays light. An Aroh build shows
              it in the stored mode, or in the first mode of the brand
              (AROH-10f, task 6050). */}
          {DESIGN_REFRESH && (
            <div className="flex flex-col gap-1.5 text-left">
              <span className="text-xs font-medium text-muted-foreground">{MODE_QUESTION}</span>
              <ModeTiles value={mode} onChange={setMode} />
              <span className="text-xs text-muted-foreground">{modeQuestionLead()}</span>
            </div>
          )}

          <OnboardingAct type="submit" loading={pending} disabled={!canSubmit}>
            Create new organization
          </OnboardingAct>
          <p className="text-center text-xs text-muted-foreground">
            Next: you land in your new workspace, ready to invite your team.
          </p>
        </form>
      )}
    </>
  );

  if (frame) {
    return (
      <OnboardingFrame
        full
        scene="setup"
        heading="Create your organization"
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
          Create a new organization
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
