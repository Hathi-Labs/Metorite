"use client";

/**
 * The join screen (SGN-4d-2, task 6947, `signin_and_joining.md` §3.2): a person
 * with no company sees each company that lets the mail domain of the address in,
 * presses Join, and is a member. `AccessGate` draws it only for a person with no
 * member row, and only while the landing is on.
 *
 * - No list and no join here: the no-company screen of before, unchanged.
 * - A session with no proof of its address: the same screen, with one more line.
 *   "Check again" on it reads the list too, so a company that opens later shows.
 * - A fault: its own screen. It never says that no company is here, and it does
 *   not offer to make one. ⚠️ After a second fault the person can go on without
 *   the list. A fault that stays, such as an older Console, must not take away
 *   the screen of before. `/signup` also opens by its address, as before.
 *
 * The name of a company and the address of its owner come from another company.
 * React draws them as text, each in its own `<bdi>`, and no link and no `title`
 * holds them.
 *
 * One component for both brands, as `MembershipStateScreen.tsx`. The rules and
 * the words are in `lib/joinCompany.ts`.
 *
 * Fences: `joinCompany.test.tsx`, `lib/joinCompany.test.ts` and
 * `e2e/join-company.spec.ts`.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";

import { OrglessAccounts } from "@/components/AccountSwitcher";
import { openAnotherSignIn, SIGN_OUT_FAILED, signInAgain, signOutOf, SWITCH_FAILED } from "@/components/onboarding/accountActs";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { ClassicCard, OnboardingFrame } from "@/components/onboarding/OnboardingFrame";
import Button from "@/components/ui/Button";
import { onboardingFrameOn } from "@/lib/designRefresh";
import { FIRST_STATE, joinActs, READING, staysWhenInvited, wordCopy, type JoinState, type OpenCompany } from "@/lib/joinCompany";
import { offersSignup, useSignupOpen } from "@/lib/signupStatus";

/** A fast answer shows no words before it (DESIGN_SYSTEM.md §11, M2). */
const QUIET_MS = 300;
/** A longer name does not fit on the act of a phone. The name is above the act too. */
const NAME_ON_ACT = 28;

type Leaving = "switch" | "signout" | "again" | null;

/** The three acts that leave this session, with one busy state and one error. */
function useAccountActs(email: string) {
  const [leaving, setLeaving] = useState<Leaving>(null);
  const [showHeld, setShowHeld] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** A good act leaves the page, so `leaving` stays on. */
  const run = async (which: Leaving, act: () => Promise<boolean | void>, failed: string) => {
    setLeaving(which);
    setError(null);
    try {
      if ((await act()) !== false) return;
      setShowHeld(true);
    } catch {
      setError(failed);
    }
    setLeaving(null);
  };
  return {
    leaving,
    showHeld,
    error,
    another: () => void run("switch", () => openAnotherSignIn(email), SWITCH_FAILED),
    signOut: () => void run("signout", () => signOutOf(email), SIGN_OUT_FAILED),
    again: () => void run("again", () => signInAgain(email), SWITCH_FAILED),
  };
}

function ErrorLine({ children }: { children: string | null }) {
  return children && <p role="alert" className="pt-1 text-center text-xs text-destructive">{children}</p>;
}

/** The address of an owner. A long one breaks before the `@`, not in the domain. */
function OwnerAddress({ owner }: { owner: string }) {
  const at = Math.max(owner.lastIndexOf("@"), 0);
  return <bdi>{owner.slice(0, at)}<wbr />{owner.slice(at)}</bdi>;
}

/** One text of `wordCopy`, with the company that the person pressed in it. */
function CompanyWords({ text, company }: { text: string; company: OpenCompany }) {
  return text.split(/(\{name\}|\{owner\})/).map((part, i) => {
    if (part === "{name}") return <bdi key={i}>{company.name}</bdi>;
    if (part === "{owner}") return <OwnerAddress key={i} owner={company.owner} />;
    return part;
  });
}

/** The line after "Continue without this check". The no-company screen may be wrong. */
export function UncheckedLine() {
  return (
    <p data-unchecked="" className="mx-auto mb-4 mt-4 max-w-md text-balance text-center text-sm text-muted-foreground">
      We could not check for your company. It may be here already.
    </p>
  );
}

/** The one line that a session with no proof adds to the no-company screen. */
export function SignInAgainLine({ email }: { email: string }) {
  const { leaving, error, again } = useAccountActs(email);
  return (
    <div data-sign-in-again="" className="mx-auto mb-4 mt-4 max-w-md text-center text-sm text-muted-foreground">
      <p className="text-balance">
        Your company may be open to people with your address. To check that, sign in again.
      </p>
      <Button variant="text" loading={leaving !== null} disabled={leaving !== null} onClick={again} className="mt-1 font-medium text-primary">
        Sign in again
      </Button>
      <ErrorLine>{error}</ErrorLine>
    </div>
  );
}

/** Nothing for a fast answer, then words. It never draws the no-company screen. */
function JoinWait() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), QUIET_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div data-join-wait="" role="status" className="flex min-h-full items-center justify-center p-8 text-sm text-muted-foreground">
      {slow && "We look for your company…"}
    </div>
  );
}

function CompanyRow({ company, only, busy, disabled, onJoin }: { company: OpenCompany; only: boolean; busy: boolean; disabled: boolean; onJoin: () => void }) {
  const { name, owner, members } = company;
  return (
    <li className="rounded-lg border border-border p-4 text-left">
      <h2 className="text-sm font-semibold text-foreground [overflow-wrap:anywhere]"><bdi>{name}</bdi></h2>
      <p className="mb-3 mt-1 text-xs text-muted-foreground">
        <span className="block [overflow-wrap:anywhere]">Owner: <OwnerAddress owner={owner} /></span>
        <span className="block">{members === 1 ? "1 member" : `${members} members`}</span>
      </p>
      <OnboardingAct
        rank={only ? "main" : "second"}
        variant={only ? "primary" : "secondary"}
        aria-label={`Join ${name}`}
        loading={busy}
        disabled={disabled}
        onClick={onJoin}
      >
        {/* One span: the act is a flex row, and its gap would stand before the name. */}
        <span>Join{name.length > NAME_ON_ACT ? null : <> <bdi>{name}</bdi></>}</span>
      </OnboardingAct>
    </li>
  );
}

export interface JoinPresses {
  read: () => void;
  press: (company: OpenCompany) => void;
  back: () => void;
  skip: () => void;
}

/** One state of the screen, without the wait and without the no-company screen. */
export function JoinCompanyView({ state, email, signupOpen, on }: { state: JoinState; email: string; signupOpen: boolean; on: JoinPresses }) {
  const account = useAccountActs(email);
  const { view, companies, busy } = state;
  const off = busy !== null || account.leaving !== null;

  let title: ReactNode;
  let next: ReactNode;
  let icon = "Building2";
  let acts: ReactNode;
  let create = false;
  if (view.at === "word") {
    const copy = wordCopy(view.word);
    const run = {
      press: () => on.press(view.company),
      back: on.back,
      read: on.read,
      "sign-in": account.again,
    }[copy.act];
    title = <CompanyWords text={copy.title} company={view.company} />;
    next = <CompanyWords text={copy.next} company={view.company} />;
    icon = view.word === "seat-waiting" || view.word === "requested" ? "Clock" : "Info";
    acts = (
      <>
        <OnboardingAct loading={busy !== null || account.leaving === "again"} disabled={off} onClick={run}>
          {copy.label}
        </OnboardingAct>
        {copy.back && (
          <OnboardingAct rank="second" variant="secondary" disabled={off} onClick={on.back}>
            Back to the list
          </OnboardingAct>
        )}
      </>
    );
  } else if (view.at === "fault") {
    title = "We could not check for your company";
    next = "It may be here already. Check your connection, then try again.";
    icon = "Info";
    acts = (
      <>
        <OnboardingAct loading={busy === READING} disabled={off} onClick={on.read}>
          Try again
        </OnboardingAct>
        {view.again && (
          <OnboardingAct rank="second" variant="secondary" disabled={off} onClick={on.skip}>
            Continue without this check
          </OnboardingAct>
        )}
      </>
    );
  } else {
    title = `You have an @${email.slice(email.lastIndexOf("@") + 1)} address`;
    next = companies.length === 1
      ? "This company lets people with your address join."
      : "These companies let people with your address join.";
    create = signupOpen;
    acts = (
      <ul className="space-y-3">
        {companies.map((c) => (
          <CompanyRow key={c.id} company={c} only={companies.length === 1} busy={busy === c.id} disabled={off} onJoin={() => on.press(c)} />
        ))}
      </ul>
    );
  }

  const head = (
    <span className="block text-balance [overflow-wrap:anywhere]">
      {title}
    </span>
  );
  const lead = (
    <>
      <span className="block text-balance [overflow-wrap:anywhere]">{next}</span>
      <span className="block">
        You signed in as <span className="break-words font-medium text-foreground">{email}</span>.
      </span>
    </>
  );
  const body = (
    <div data-join={view.at === "word" ? view.word : view.at} aria-busy={busy !== null || undefined}>
      <div className="space-y-2">{acts}</div>
      {/* The accounts that this browser holds, each with its own sign-out. */}
      {account.showHeld && <div className="mt-4"><OrglessAccounts /></div>}
      <ErrorLine>{account.error}</ErrorLine>
      <div className="mt-4 flex flex-wrap items-center justify-center gap-x-6 gap-y-2">
        {create && (
          <div className="basis-full text-center">
            <Button variant="text" href="/signup" disabled={off}>
              Create a new company
            </Button>
          </div>
        )}
        <Button variant="text" loading={account.leaving === "switch"} disabled={off} onClick={account.another}>
          Use another address
        </Button>
        <Button variant="text" loading={account.leaving === "signout"} disabled={off} onClick={account.signOut}>
          Sign out
        </Button>
      </div>
    </div>
  );
  if (onboardingFrameOn()) {
    return (
      <OnboardingFrame full scene="welcome" heading={head} lead={lead}>
        {body}
      </OnboardingFrame>
    );
  }
  return (
    <div className="flex min-h-full items-center justify-center p-4 sm:p-8">
      <ClassicCard icon={icon} heading={head} lead={lead}>
        {body}
      </ClassicCard>
    </div>
  );
}

export function JoinCompany({
  email,
  onOpen,
  onStay,
  noCompany,
}: {
  email: string;
  /** Read the access again. It throws when nobody could answer (`checkAccessAgain`). */
  onOpen: () => Promise<void>;
  /** Says if this screen stays when the access read says `invited` (`staysWhenInvited`). */
  onStay: (stay: boolean) => void;
  /** The no-company screen, with what this screen adds to it. */
  noCompany: (extra: { notice: ReactNode; onCheckAgain: () => Promise<void> }) => ReactNode;
}) {
  const [state, setState] = useState<JoinState>(FIRST_STATE);
  const signupOpen = useSignupOpen();
  const [on] = useState(() => joinActs((patch) => setState((s) => ({ ...s, ...patch }))));
  // One read when the screen opens. Strict Mode runs the effect two times, and
  // `joinActs` runs one act at a time, so the second one sends nothing.
  useEffect(() => {
    void on.read();
  }, [on]);

  const stay = staysWhenInvited(state);
  useEffect(() => {
    onStay(stay);
    return () => onStay(false);
  }, [stay, onStay]);

  // The control that had the focus is gone when the view changes, so the heading
  // takes it. Not after the wait, because no person pressed. Not from one
  // no-company screen to the next, because the control is still there.
  const { view } = state;
  const before = useRef(view);
  useEffect(() => {
    const from = before.current;
    before.current = view;
    if (from === view || from.at === "wait" || (from.at === "none" && view.at === "none")) return;
    const heading = document.querySelector("h1");
    heading?.setAttribute("tabindex", "-1");
    heading?.focus();
  }, [view]);

  if (view.at === "wait") return <JoinWait />;
  if (view.at === "none") {
    const lines = { "sign-in": <SignInAgainLine email={email} />, unchecked: <UncheckedLine /> };
    return noCompany({
      notice: view.note && lines[view.note],
      onCheckAgain: async () => {
        await onOpen();
        await on.read();
      },
    });
  }
  return <JoinCompanyView state={state} email={email} signupOpen={offersSignup(signupOpen)} on={{ ...on, press: (company) => void on.press(company, onOpen) }} />;
}
