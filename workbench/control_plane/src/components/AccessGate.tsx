"use client";

/**
 * AccessGate — blocks direct navigation to a route the member cannot reach.
 *
 * Enforcement seam 4 (spec §5). Complements the sidebar filter: hiding a link
 * does nothing about someone typing the URL, and a page that renders its shell
 * and then fills with 403s is a confusing way to learn you lack access.
 *
 * This is presentation. The data behind every one of these pages is gated at
 * the gateway; this just replaces a wall of failed requests with one clear
 * sentence.
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import { usePathname } from "next/navigation";
import { useSession } from "next-auth/react";
import Link from "next/link";
import { useAccess } from "@/components/AccessProvider";
import { canSeePath, checkAccessAgain, closedState, isOrgless } from "@/lib/access";
import OrgLinkGate from "@/components/OrgLinkGate";
import { productName } from "@/lib/brand";
import { JoinCompany } from "@/components/onboarding/JoinCompany";
import { MembershipStateScreen } from "@/components/onboarding/MembershipStateScreen";
import { NoMembership } from "@/components/onboarding/NoMembership";

/**
 * An org-aware link (`?org=`) is settled FIRST, before the org-less arm and
 * before the route check: the link may belong to another signed-in account,
 * and that account may reach what this one cannot (`OrgLinkGate.tsx`).
 */
export default function AccessGate({ children }: { children: React.ReactNode }) {
  return (
    <OrgLinkGate>
      <RouteGate>{children}</RouteGate>
    </OrgLinkGate>
  );
}

function RouteGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? "/";
  const { access, loading, refresh } = useAccess();
  // The display name of the session greets an org-less person (task 6341).
  // `AppShell` reads the same session, so a provider is always above.
  const { data: session } = useSession();
  // SGN-4d-2: the person pressed Join, so an invited row can be of that press.
  const [joining, setJoining] = useState(false);

  // Don't flash "no access" before the first resolution lands.
  if (loading) return <>{children}</>;

  // An unauthenticated viewer is middleware's problem (sign-in redirect), not
  // ours — showing them "access denied" would misdescribe the situation.
  if (!access.authenticated) return <>{children}</>;

  // ── The ORG-LESS arm (D51 / WS-35) — checked BEFORE `canSeePath` ──────────
  //
  // Before 2026-08-24 this sat AFTER the canSeePath pass, which made it
  // unreachable on exactly the pages that matter: the home page and the floor
  // panes are visible to every authenticated member, so an org-less sign-in
  // fell straight through onto a working-looking dashboard (the owner's live
  // report). Org-less now takes over every in-shell route — /signin and
  // /signup stay reachable because AppShell's chromeless branch returns
  // before this gate mounts.
  //
  // The fork below is where the owner's stray-duplicate-org worry lives: an
  // uninvited-but-legitimate employee, or a founder about to set up their
  // company, must be told which of the two they are and what each path looks
  // like. An invited colleague does not reach that fork: the first admitted
  // sign-in activates them on both planes (D50.3), and a session that was open
  // before the invitation reads the invited screen below.
  //
  // SGN-2: a paused, removed or invited person holds a row in a company, so
  // "Create my company" and "I was invited" are false for them. They read the
  // screen of their own state. `AppShell` draws no app around it, because
  // `isOrgless` is true for each of these states.
  //
  // ⚠️ One case waits. A press on Join can end with an invited row, such as when
  // no seat is free. "Sign in again to open it" is false then, so the join screen
  // stays with its own words (`staysWhenInvited`). A reload shows the invited
  // screen, because nothing of the press is left (§7 of the spec).
  const closed = closedState(access);
  const joinStays = joining && closed === "invited";
  if (closed && !joinStays) {
    return <MembershipStateScreen state={closed} company={access.membership_company} email={access.email ?? ""} />;
  }

  if (isOrgless(access)) {
    const email = access.email ?? "";
    const noCompany = (extra?: Pick<Partial<React.ComponentProps<typeof NoMembership>>, "notice" | "onCheckAgain">) => (
      <NoMembership
        email={email}
        name={session?.user?.name}
        onCheckAgain={() => checkAccessAgain(refresh)}
        {...extra}
      />
    );
    // SGN-4d-2: the gateway says `none` only with the landing on, for a person
    // with no member row. That person can join by the mail domain. With the
    // landing off the state is null: no request goes out, and nothing waits.
    if (access.membership_state !== "none" && !joinStays) return noCompany();
    return (
      <JoinCompany
        key={email}
        email={email}
        onOpen={() => checkAccessAgain(refresh)}
        onStay={setJoining}
        noCompany={noCompany}
      />
    );
  }

  if (canSeePath(access, pathname)) return <>{children}</>;

  const suspended = !access.is_active;

  return (
    <div className="flex h-full items-center justify-center p-8">
      <div className="max-w-md rounded-xl border border-border bg-card p-8 text-center">
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-muted">
          <Icon name="ShieldOff" size={20} className="text-muted-foreground" />
        </div>
        {/* A second-level heading, because the app bar holds the first (`pageHeading.test.ts`). */}
        <h2 className="text-base font-semibold text-foreground">
          {suspended ? "Your account is not active" : "You don't have access to this"}
        </h2>
        <p className="mt-2 text-sm text-muted-foreground">
          {suspended
            ? "Your membership is suspended or pending. An organization admin can reactivate it."
            : `This part of ${productName()} isn't enabled for your account. An organization admin can grant access from Organisation → Members & roles.`}
        </p>
        <Link
          href="/chat"
          className="mt-6 inline-flex items-center rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground tech-transition hover:bg-primary-hover"
        >
          Back to Chat
        </Link>
        {/* The one page that explains this refusal. It is ungated, so it opens
            for exactly the member who is looking at this card. Since
            2026-10-05 it is a People tab, not a sidebar pane, so this card is
            its most useful door. */}
        {!suspended && (
          <p className="mt-3 text-xs">
            <Link href="/people/access" className="text-primary hover:underline">
              See what you can reach, and why
            </Link>
          </p>
        )}
      </div>
    </div>
  );
}
