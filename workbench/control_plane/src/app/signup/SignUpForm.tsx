"use client";

import { signIn, signOut, useSession } from "next-auth/react";
import { useRef, useState } from "react";

import type { ConfiguredProvider } from "@/authPosture";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { forgetThisDevice } from "@/lib/push";
import { clearOutbox } from "@/lib/chatOutbox";
import { Input, Select } from "@/components/ui/Input";
import { RESERVED_LABELS, SLUG_RE, suggestSlug } from "@/lib/subdomain";

import { signInErrorMessage } from "../signin/errorCopy";
import { pressProvider } from "../signin/seatWaiting";
import { arohLook, productName } from "@/lib/brand";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import { ProviderButtons } from "@/components/onboarding/ProviderButtons";
import { DESIGN_REFRESH, onboardingFrameOn } from "@/lib/designRefresh";
import { MODE_QUESTION, ModeTiles, modeQuestionLead } from "@/components/onboarding/ModeQuestion";
import { markModeAsked, saveModeChoice } from "@/lib/theme/storage";
import type { ThemeMode } from "@/lib/theme/types";
import { JoinInstead } from "./JoinInstead";
import { DomainJoinLine } from "./DomainJoinLine";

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
 * The team size that both forms start with: the seats of a new company.
 *
 * ⚠️ Each form that shows the field SENDS its value, so the gateway default
 * applies only to the one-field form of Aroh.
 * It must equal the gateway's `signup_default_core_seats` (5). Five is Q3 of
 * `signin_and_joining.md` §6.2, which Vijay approved on 2026-12-27 (task 6610).
 * One was a dead end: the founder took the only seat, and the first colleague
 * they invited was refused at the cap. Fence: `signup.test.ts`, which reads the
 * number of the gateway.
 */
const START_TEAM_SIZE = "5";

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
        <li key={s.label} aria-current={s.state === "current" ? "step" : undefined} className="flex flex-1 flex-col items-center text-center">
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
              <span aria-hidden>{s.state === "done" ? "✓" : i + 1}</span>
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
            {s.state === "done" && <span className="sr-only">, done</span>}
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

/**
 * The sign-up page. An Aroh build draws the form of task 6341
 * (`ArohSignUpForm`, below). The default brand draws the form below,
 * unchanged (Ishaan, 2026-12-16: the new onboarding is Aroh only).
 * The brand is fixed for a build, so each build always takes one arm.
 */
export default function SignUpForm({
  providers,
  joinDomain = null,
}: {
  providers: ConfiguredProvider[];
  /** SGN-5: the domain that the form offers its founder, or null for no line. */
  joinDomain?: string | null;
}) {
  const props = { providers, joinDomain };
  return arohLook() ? <ArohSignUpForm {...props} /> : <ClassicSignUpForm {...props} />;
}

function ClassicSignUpForm({
  providers,
  joinDomain,
}: {
  providers: ConfiguredProvider[];
  joinDomain: string | null;
}) {
  const { data: session } = useSession();
  // SGN-5: ON for a new company. A form with no line sends no choice.
  const [domainJoin, setDomainJoin] = useState(true);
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
  // born with. They are trial seats, so a founder who works alone pays nothing.
  const [teamSize, setTeamSize] = useState(START_TEAM_SIZE);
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
          ...(joinDomain ? { domain_join: domainJoin } : {}),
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
        <div className="mt-4 rounded-md border border-border bg-secondary px-4 py-3 text-sm text-foreground/80">
          Does your company already use {productName()}? Don&apos;t create a
          duplicate — ask your organization&apos;s admin to invite your email
          address, then simply sign in.
        </div>
      )}

      {error && (
        <div role="alert" className="mt-4 rounded-md border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-destructive">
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
                  signIn(p.id, { callbackUrl: "/signup" }, pressProvider(p.id));
                }}
              >
                {p.label}
              </OnboardingAct>
            ))
          )}
        </div>
      ) : (
        // QA-1 (task 679): the hint is outside the label, so the name of a field stays short.
        // `aria-describedby` reads the hint after it, and the live region reads an error.
        <form className="mt-6 flex flex-col gap-4" onSubmit={onSubmit}>
          <div className="flex flex-col gap-1 text-left">
            <label htmlFor="signup-org" className="text-xs font-medium text-muted-foreground">
              <span>Organization name</span>
            </label>
            <Input
              id="signup-org"
              inputSize="lg"
              value={displayName}
              onChange={(e) => {
                setDisplayName(e.target.value);
                if (!slugTouched) setSlug(suggestSlug(e.target.value));
              }}
              placeholder="Acme Inc"
              autoComplete="organization"
            />
          </div>

          <div className="flex flex-col gap-1 text-left">
            <label htmlFor="signup-slug" className="text-xs font-medium text-muted-foreground">
              <span>Workspace address</span>
            </label>
            <Input
              id="signup-slug"
              aria-describedby="signup-slug-hint"
              aria-invalid={(trimmedSlug !== "" && !slugOk) || undefined}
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
            <div id="signup-slug-hint" aria-live="polite" className="contents">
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
            </div>
          </div>

          <div className="flex flex-col gap-1 text-left">
            <label htmlFor="signup-state" className="text-xs font-medium text-muted-foreground">
              <span>Registered state</span>
            </label>
            <Select
              id="signup-state"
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
          </div>

          <div className="flex flex-col gap-1 text-left">
            <label htmlFor="signup-team" className="text-xs font-medium text-muted-foreground">
              <span>How many people will use {productName()}?</span>
            </label>
            <Input
              id="signup-team"
              aria-describedby="signup-team-hint"
              aria-invalid={(teamSize.trim() !== "" && !teamSizeOk) || undefined}
              inputSize="lg"
              type="number"
              min={1}
              max={MAX_TEAM_SIZE}
              value={teamSize}
              onChange={(e) => setTeamSize(e.target.value)}
              autoComplete="off"
            />
            <div id="signup-team-hint" aria-live="polite" className="contents">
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
            </div>
          </div>

          <div className="flex flex-col gap-1 text-left">
            <label htmlFor="signup-gstin" className="text-xs font-medium text-muted-foreground">
              <span>GSTIN (optional)</span>
            </label>
            <Input
              id="signup-gstin"
              aria-describedby="signup-gstin-hint"
              aria-invalid={!gstinOk || undefined}
              inputSize="lg"
              value={gstin}
              onChange={(e) => setGstin(e.target.value)}
              placeholder="27AAPFU0939F1ZV"
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
            />
            <div id="signup-gstin-hint" aria-live="polite" className="contents">
            {trimmedGstin !== "" && !gstinOk && (
              <span className="text-xs text-destructive">
                That GSTIN does not look valid.
              </span>
            )}
            </div>
          </div>

          {joinDomain && (
            <DomainJoinLine domain={joinDomain} company={displayName} checked={domainJoin} onChange={setDomainJoin} />
          )}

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
      <JoinInstead />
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

// ══ The Aroh form (task 6341) ════════════════════════════════════════════════
//
// The name first, the address as one quiet line made from it, and a submit
// that checks each field that the form asks. With `signupOneField()`, the
// form asks only the company name. The default brand never draws it.

/**
 * True when the Aroh form asks ONE thing, the company name (task 6341). This
 * is Aroh's setting (Ishaan, 2026-12-16): `NEXT_PUBLIC_SIGNUP_ONE_FIELD=1` in
 * `deploy/gcp/env/workbench.env.local.template`. The gateway half sets
 * `SIGNUP_STATE_OPTIONAL=true` and `SIGNUP_MAX_TEAM_SIZE=250`. A body with
 * only the name gets the gateway's `signup_default_core_seats`, which is 5 on
 * both products (SGN-6).
 *
 * Unset, the Aroh form asks the registered state, the GSTIN and the team
 * size too. The default brand never reads it: `ClassicSignUpForm` asks all
 * three, and keeps D33.4a (a required state, a checked GSTIN) and D123.3 (a
 * cap of ten). Both forms start the team size at `START_TEAM_SIZE`.
 *
 * ⚠️ Read the literal `process.env.NEXT_PUBLIC_SIGNUP_ONE_FIELD`. Next inlines
 * only that form into the browser bundle (`publicFlags.test.ts`). It is read
 * at render, so a test can set it with `vi.stubEnv`.
 */
export function signupOneField(): boolean {
  return process.env.NEXT_PUBLIC_SIGNUP_ONE_FIELD === "1";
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
 * The signed-out step of the Aroh form (task 6341): the hop answered 401, so
 * the form offers the doors. The one-click providers draw through
 * `ProviderButtons`, of equal weight. The email path needs an address, so it
 * is an act to the sign-in page, which comes back here. So the step is never
 * empty when email is the only provider: then "Continue with email" is the
 * main act.
 */
export function ArohSignedOutStep({
  providers,
  pending,
  onPick,
}: {
  providers: ConfiguredProvider[];
  pending: string | null;
  onPick: (id: ConfiguredProvider["id"]) => void;
}) {
  const oauth = providers.filter((p) => p.kind !== "email");
  const emailProvider = providers.find((p) => p.kind === "email");
  return (
    <div data-signup-signed-out="" className="mt-6 flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">
        Sign in with your work account to create an organization.
      </p>
      {providers.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No sign-in provider is configured for this deployment.
        </p>
      ) : (
        <>
          <ProviderButtons providers={oauth} pending={pending} onPick={onPick} />
          {emailProvider && (
            <OnboardingAct
              href={`/signin?callbackUrl=${encodeURIComponent("/signup")}`}
              rank={oauth.length === 0 ? "main" : "second"}
              variant={oauth.length === 0 ? "primary" : "secondary"}
              disabled={pending !== null}
            >
              Continue with email
            </OnboardingAct>
          )}
        </>
      )}
    </div>
  );
}

function ArohSignUpForm({
  providers,
  joinDomain,
}: {
  providers: ConfiguredProvider[];
  joinDomain: string | null;
}) {
  const { data: session } = useSession();
  // SGN-5: ON for a new company. A form with no line sends no choice.
  const [domainJoin, setDomainJoin] = useState(true);
  // The refresh frame (AROH-8), or the Aroh look of it (AROH-10f, task 6050).
  const frame = onboardingFrameOn();
  // Task 6341: the one-field form of Aroh. Unset, the form asks the
  // registered state, the team size and the GSTIN too, as before.
  const oneField = signupOneField();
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
  const [state, setState] = useState("");
  const [gstin, setGstin] = useState("");
  // How many people will use the product — the Core seats the new
  // organization is born with. They are trial seats, so a founder who works
  // alone pays nothing.
  const [teamSize, setTeamSize] = useState(START_TEAM_SIZE);
  // A submit with a blank state shows its error under the field.
  const [stateMissing, setStateMissing] = useState(false);
  const stateRef = useRef<HTMLSelectElement>(null);
  const teamSizeRef = useRef<HTMLInputElement>(null);
  const gstinRef = useRef<HTMLInputElement>(null);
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
  const trimmedGstin = gstin.trim().toUpperCase();
  const stateOk = state !== "";
  const gstinOk = trimmedGstin === "" || GSTIN_RE.test(trimmedGstin);
  // Advisory UX only — `signup.py`'s `_team_size` is the fence, and it owns the
  // bound. Mirrored here so a typo is caught before the round trip.
  const teamSizeOk =
    /^[0-9]+$/.test(teamSize.trim()) &&
    Number(teamSize.trim()) >= 1 &&
    Number(teamSize.trim()) <= MAX_TEAM_SIZE;
  // The one-field form asks none of the three, so none can block it.
  const detailsOk = oneField || (stateOk && gstinOk && teamSizeOk);
  const canSubmit = nameGiven && slugOk && detailsOk && !pending;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (pending) return;
    if (!canSubmit) {
      // No name: say so under the field. A name that makes no usable address
      // has opened the address field, with its reason, so the focus goes there.
      if (!nameGiven) {
        setNameMissing(true);
        nameRef.current?.focus();
      } else if (!slugOk) {
        setEditingSlug(true);
        slugRef.current?.focus();
      } else {
        // The form without the flag: the first of the state, the team size
        // and the GSTIN that needs a fix takes the focus.
        setStateMissing(!stateOk);
        (!stateOk ? stateRef : !teamSizeOk ? teamSizeRef : gstinRef).current?.focus();
      }
      return;
    }
    setError(null);
    setWrongAddress(false);
    setPending(true);
    try {
      // POSTs to the NEXT hop, never the gateway directly: the gateway's
      // provision route is BFF-internal and session-email-only, so the hop is
      // what attaches the acting identity. The owner is the session email,
      // added server-side (R11). The one-field form (Aroh) sends only the name
      // and the address, and the gateway grants its
      // `signup_default_core_seats`. The form without the flag sends the
      // state, the GSTIN and the team size too.
      const res = await fetch("/api/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...(joinDomain ? { domain_join: domainJoin } : {}),
          ...(oneField
            ? { slug: trimmedSlug, display_name: displayName.trim() }
            : {
                slug: trimmedSlug,
                display_name: displayName.trim(),
                registered_state: state,
                gstin: trimmedGstin,
                // A NUMBER on the wire, not the input's string: the gateway
                // accepts both, and sending the typed value keeps the
                // contract obvious.
                team_size: Number(teamSize.trim()),
              }),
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
        // THEME-1: the form no longer asks "Light or dark?" (task 6341, a
        // short form in both positions of the flag). The founder keeps the
        // mode that this page shows, and the marker records it as the
        // answer. So the question dialog never opens over the welcome, and a
        // sign-out does not lose the answer. The member changes it later in
        // Settings.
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
        <div role="alert" className="mt-4 rounded-md border border-destructive/20 bg-destructive/5 px-4 py-3 text-sm text-destructive">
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
        <ArohSignedOutStep
          providers={providers}
          pending={providerPending}
          onPick={(id) => {
            setProviderPending(id);
            signIn(id, { callbackUrl: "/signup" }, pressProvider(id));
          }}
        />
      ) : (
        <form className="mt-6 flex flex-col gap-6" onSubmit={onSubmit}>
          <div className="flex flex-col gap-2 text-left">
            <label htmlFor="signup-org" className="flex">
              <span className="text-sm font-medium text-foreground">
                What is your company called?
              </span>
            </label>
            <Input
              id="signup-org"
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
              <span id="signup-name-error" role="alert" className="text-xs text-destructive">
                Type the name of your company.
              </span>
            )}
          </div>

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
            <div className="flex flex-col gap-1 text-left">
              <label htmlFor="signup-slug" className="flex">
                <span className="text-xs font-medium text-muted-foreground">
                  Your address
                </span>
              </label>
              <Input
                id="signup-slug"
                aria-describedby="signup-slug-hint"
                aria-invalid={((trimmedSlug !== "" && !slugOk) || (trimmedSlug === "" && nameGiven)) || undefined}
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
              <div id="signup-slug-hint" aria-live="polite" className="contents">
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
              </div>
            </div>
          )}

          {/* Task 6341: the form without the flag (Metorite) asks the three
              that it asked before, with the same checks (D33.4a, D123.3).
              The one-field form of Aroh asks none of them. */}
          {!oneField && (
            <>
              <div className="flex flex-col gap-2 text-left">
                <label htmlFor="signup-state" className="flex">
                  <span className="text-sm font-medium text-foreground">Registered state</span>
                </label>
                <Select
                  id="signup-state"
                  ref={stateRef}
                  inputSize="lg"
                  value={state}
                  onChange={(e) => {
                    setState(e.target.value);
                    if (e.target.value !== "") setStateMissing(false);
                  }}
                  aria-required="true"
                  aria-invalid={stateMissing || undefined}
                  aria-describedby={stateMissing ? "signup-state-error" : undefined}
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
                {stateMissing && (
                  <span id="signup-state-error" role="alert" className="text-xs text-destructive">
                    Choose the state where your company is registered.
                  </span>
                )}
              </div>

              <div className="flex flex-col gap-2 text-left">
                <label htmlFor="signup-team" className="flex">
                  <span className="text-sm font-medium text-foreground">
                    How many people will use {productName()}?
                  </span>
                </label>
                <Input
                  id="signup-team"
                  aria-describedby="signup-team-hint"
                  ref={teamSizeRef}
                  inputSize="lg"
                  type="number"
                  min={1}
                  max={MAX_TEAM_SIZE}
                  value={teamSize}
                  onChange={(e) => setTeamSize(e.target.value)}
                  autoComplete="off"
                  aria-invalid={(teamSize.trim() !== "" && !teamSizeOk) || undefined}
                />
                <div id="signup-team-hint" aria-live="polite" className="contents">
                {teamSize.trim() !== "" && !teamSizeOk ? (
                  <span className="text-xs text-destructive">
                    Enter a whole number between 1 and {MAX_TEAM_SIZE}.
                  </span>
                ) : (
                  // The standing explanation. It has to say that inviting
                  // people LATER is fine, or the founder reads the field as a
                  // permanent commitment and picks a number to be safe.
                  <span className="text-xs text-muted-foreground">
                    {frame
                      ? "You can change this later."
                      : "Sets how many seats your workspace starts with, you included. You can change this later from Settings."}
                  </span>
                )}
                </div>
              </div>

              <div className="flex flex-col gap-2 text-left">
                <label htmlFor="signup-gstin" className="flex">
                  <span className="text-sm font-medium text-foreground">
                    GSTIN <span className="font-normal text-muted-foreground">(optional)</span>
                  </span>
                </label>
                <Input
                  id="signup-gstin"
                  aria-describedby="signup-gstin-hint"
                  ref={gstinRef}
                  inputSize="lg"
                  value={gstin}
                  onChange={(e) => setGstin(e.target.value)}
                  placeholder="e.g. 27AAPFU0939F1ZV"
                  autoCapitalize="characters"
                  autoCorrect="off"
                  spellCheck={false}
                  aria-invalid={(trimmedGstin !== "" && !gstinOk) || undefined}
                />
                <div id="signup-gstin-hint" aria-live="polite" className="contents">
                {trimmedGstin !== "" && !gstinOk && (
                  <span className="text-xs text-destructive">
                    That GSTIN does not look valid.
                  </span>
                )}
                </div>
              </div>
            </>
          )}

          {joinDomain && (
            <DomainJoinLine domain={joinDomain} company={displayName} checked={domainJoin} onChange={setDomainJoin} />
          )}

          <div className="flex flex-col gap-3">
            {/* Never disabled before a submit: a grey act reads as broken.
                The submit checks each field that the form asks (task 6341). */}
            <OnboardingAct type="submit" loading={pending}>
              Create my company
            </OnboardingAct>
            <p className="text-pretty text-left text-xs leading-relaxed text-muted-foreground">
              Next: you land in your new workspace, ready to invite your team.
            </p>
          </div>
        </form>
      )}
      <JoinInstead />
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
    <div className="flex min-h-dvh items-center justify-center bg-background p-10">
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
