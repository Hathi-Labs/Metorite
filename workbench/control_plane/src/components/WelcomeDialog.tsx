"use client";

/**
 * WelcomeDialog — the first-run moment, and the first sign-in question.
 *
 * Three steps, in ONE dialog, so a member never sees two in a row:
 *
 * 1. **The question** (NS-7, `navigation_shell.md` §8.4). "What will you do
 *    most here?", with six answers and "Skip for now". The answer picks a
 *    preset (`presets.ts`), which orders My Day's cards and the command
 *    bar's jobs. Every member is asked on their first visit, invited members
 *    too: the trigger is a layout the server holds as "never asked"
 *    (`answered` null). "Skip for now" is stored as a choice, so nobody is
 *    asked twice, and it stars nothing away: every app shows. "Change my
 *    layout" in the account menu asks again (`CHANGE_LAYOUT`).
 * 2. **The apps** (owner, 2026-10-11). After an answer, "Choose the apps for
 *    your sidebar" lists every app the member holds, by category, with a
 *    tick on each app that shows. "Done" saves the answer and the stars in
 *    ONE write. On a first visit, the X or Escape saves the answer with the
 *    ticks it started with, so an answer is never lost. Asked again from
 *    the menu, the X or Escape closes and writes NOTHING, as "Keep my
 *    layout" does. "Back" goes to the question.
 *    - A first answer ticks every Personal Center app and the preset's apps
 *      (`answerStars`, "Personal + preset").
 *    - Asked again, the same answer ticks the member's CURRENT stars. A
 *      different answer ticks that answer's defaults instead.
 * 3. **The founder's welcome** (CP-2c, owner directive 2026-08-24). Armed by
 *    `?welcome=new-org`, which `SignUpForm` appends to its post-create
 *    redirect. It says "your organization is ready" and "here is where you
 *    add your team". With the question on, it is the step after the apps.
 *    An Aroh build says "Your company is ready" and leads to the first win,
 *    "Connect my email", then "Invite my team" (task 6341, `ArohInviteBody`).
 *    Its founder is never asked the layout question. The default brand keeps
 *    this step as it was.
 *    With the guide's switch on for the org (`GUIDE_ORGS`, WS-OB GD-5a), it
 *    also offers "Show me around", which closes the dialog and starts the
 *    tour (`assistant_guide.md` §4.1).
 *
 * **One dialog (OB-4, D150).** Where My Day draws the Get started card
 * (`oneWelcome`), a first visit has step 1 only, titled "Welcome to {Org}".
 * The answer saves its default apps at once. Step 3 leaves, because the card
 * holds "Invite your team". "Change my layout" keeps steps 1 and 2. The founder
 * of an Aroh build keeps step 3: it is the only dialog that person sees.
 * "Show me around" stands beside "Skip for now" (GD-5b, `offersTour`). It is the
 * same way out, and then the tour starts.
 *
 * ⚠️ A read that fails asks nothing. "Never asked" is a fact only the server
 * knows, and asking on a fault would ask a member who already answered.
 *
 * ⚠️ A WRITE that fails never holds the member here (round 2). Every way out
 * closes first, the choice holds for this page, and one toast says the save
 * did not land. A later visit asks again, because the server still says
 * "never asked".
 *
 * With the shell nav off (`shellNavOn`), only the founder's welcome exists,
 * exactly as before NS-7.
 *
 * Dismissing the welcome closes it AT ONCE, in local state, and then strips
 * the query with `history.replaceState` (OB-0, owner report 2026-11-01). A
 * reload, a share of the URL or the back button then cannot summon it again
 * (no localStorage: a second founder on a shared machine still gets their
 * own). ⚠️ Never `router.replace` here. It waits on a server round trip, and
 * the dialog stayed open until that round trip ended. On a slow server no way
 * out did anything. "Invite my team" also navigates in the same click, so the
 * replace lost, and Back brought the dialog back. Fence:
 * `e2e/shell-presets.spec.ts`, "a slow server never holds the founder's
 * welcome open".
 *
 * Renders through the ONE Modal primitive (`components/ui/Modal`).
 * `useSearchParams` requires a Suspense boundary at build. The default export
 * carries it so AppShell can mount this bare.
 */

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import Modal from "@/components/ui/Modal";
import { OnboardingAct } from "@/components/onboarding/OnboardingAct";
import { useToast } from "@/components/ui/Toast";
import { useViewMode } from "@/components/ViewModeProvider";
import { canSeePath } from "@/lib/access";
import { arohLook, productName } from "@/lib/brand";
import { onboardingFrameOn } from "@/lib/designRefresh";
import { visibleSections, type NavSection } from "@/lib/nav";
import { chatFirstOn } from "@/lib/shell/chatFlag";
import { getStartedCardOn } from "@/lib/shell/getStartedFlag";
import { TOUR_GUIDE_ID, TOUR_HREF, startGuide, useGuideAllowed } from "@/lib/shell/guide";
import {
  ANSWERS,
  EMPTY_SHELL,
  QUESTION,
  answerStars,
  canStar,
  presetById,
  presetExtras,
  starredHrefs,
  starrableHeld,
  starsToSave,
  type PresetId,
} from "@/lib/shell/presets";
import { myDayOn } from "@/lib/shell/myDayFlag";
import { launcherGroups, shellNavOn } from "@/lib/shell/shellNav";
import {
  layoutQuestionOpen,
  offersTour,
  oneWelcome,
  setWelcomeOpen,
  skipsAppsStep,
  welcomeTitle,
  withoutWelcome,
} from "@/lib/shell/welcomeSteps";
import { useModeQuestionPending } from "@/lib/theme/modeQuestion";
import { CHANGE_LAYOUT, askedInThisPage, markAsked, saveShellPrefs, useShellPrefs } from "@/lib/shell/shellPrefs";

export const WELCOME_PARAM = "welcome";
export const WELCOME_NEW_ORG = "new-org";

/** The title of step 2. */
export const APPS_STEP = "Choose the apps for your sidebar";

/** "Projects, Approvals and Chat". */
function listWords(words: readonly string[]): string {
  if (words.length <= 1) return words.join("");
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/** Step 2's list: every app the member may star, by category. */
export function appChoices(sections: readonly NavSection[]): NavSection[] {
  return launcherGroups(sections)
    .map((g) => ({ ...g, items: g.items.filter(canStar) }))
    .filter((g) => g.items.length > 0);
}

/**
 * The founder's welcome. With `onTour` (the guide's switch is on for the
 * org, WS-OB GD-5a), it offers "Show me around". That button closes the
 * dialog by the same path as "Explore on my own first", then starts the
 * tour. The tour never starts by itself (D-GD-1, `assistant_guide.md` §4.1).
 */
export function InviteBody({
  onDone,
  onTour,
  canConnect = true,
}: {
  onDone: () => void;
  onTour?: () => void;
  /** Aroh only (task 6341): false when the member cannot open the Email app. */
  canConnect?: boolean;
}) {
  // Task 6341: an Aroh build leads to "Connect my email". The default brand
  // keeps the body below, unchanged. `InviteBody` has no hook, so the early
  // return keeps the order of hooks.
  if (arohLook()) return <ArohInviteBody onDone={onDone} onTour={onTour} canConnect={canConnect} />;
  return (
    <div className="flex flex-col gap-4 p-4">
      <p className="text-sm text-muted-foreground">
        Working with a team? Invite them from{" "}
        <span className="font-medium text-foreground">Settings → Organization</span>{" "}
        — each teammate gets an email, signs in with their own address, and lands
        straight in your workspace.
      </p>
      {/* Three buttons do not fit one row in this dialog, and a wrapped row
          left "Invite my team" alone. With the tour button they stand in ONE
          column, each the full width. Two buttons keep the row. */}
      <div className={onTour ? "flex flex-col gap-2" : "flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:justify-end"}>
        <Button variant="secondary" className={onTour ? "w-full" : ""} onClick={onDone}>
          Explore on my own first
        </Button>
        {onTour ? (
          <Button variant="secondary" className="w-full" onClick={onTour}>
            Show me around
          </Button>
        ) : null}
        <Link href="/settings/organization" onClick={onDone} className={onTour ? "block" : undefined}>
          <Button className="w-full">Invite my team</Button>
        </Link>
      </div>
    </div>
  );
}

/** Where "Connect my email" goes: the connect choices of the Email app. */
export const CONNECT_EMAIL_HREF = "/email?connect=1";

/** The title of the founder's welcome (task 6341). */
export const NEW_COMPANY_TITLE = "Your company is ready";

/** The lead of the founder's welcome: the first win is the member's email. */
export function newCompanyLead(): string {
  return `Start by connecting your email. ${productName()} brings all your inboxes into one place and sorts them for you.`;
}

/**
 * True when the founder's welcome takes the act system of the sign-in card
 * (task 6341): an Aroh build with the onboarding frame. The default brand
 * never draws `ArohInviteBody`, so it keeps main's `InviteBody`.
 */
export function welcomeInFrame(): boolean {
  return arohLook() && onboardingFrameOn();
}

/**
 * The founder's welcome of an Aroh build (task 6341). The first win is the email: "Connect my
 * email" is the main act, "Invite my team" the second, and "Look around
 * first" the quiet way out. With `canConnect` false (the member cannot open
 * the Email app), "Invite my team" is the main act instead.
 *
 * With `onTour` (the guide's switch is on for the org, WS-OB GD-5a), it also
 * offers "Show me around". That button closes the dialog by the same path as
 * "Look around first", then starts the tour. The tour never starts by itself
 * (D-GD-1, `assistant_guide.md` §4.1).
 *
 * Every act closes the dialog first (`onDone`), and a link then navigates in
 * the same click (OB-0).
 */
export function ArohInviteBody({
  onDone,
  onTour,
  canConnect = true,
}: {
  onDone: () => void;
  onTour?: () => void;
  canConnect?: boolean;
}) {
  if (welcomeInFrame()) {
    // Task 6341: the acts of the sign-in card. The main act is the dark
    // pill with the seed, each other act is the outlined pill, and "Look
    // around first" is a muted text act. `OnboardingAct` draws each pill.
    // The popup carries `rf-frame` (below), so the pills take their colours.
    return (
      <div className="flex flex-col gap-3 px-6 pb-6 pt-5" data-testid="welcome-acts">
        {canConnect && (
          <OnboardingAct href={CONNECT_EMAIL_HREF} onClick={onDone}>
            Connect my email
          </OnboardingAct>
        )}
        <OnboardingAct href="/settings/organization" onClick={onDone} rank={canConnect ? "second" : "main"}>
          Invite my team
        </OnboardingAct>
        {onTour ? (
          <OnboardingAct rank="second" onClick={onTour}>
            Show me around
          </OnboardingAct>
        ) : null}
        <Button size="lg" variant="text" className="w-full font-normal" onClick={onDone}>
          Look around first
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4 p-4">
      {/* Three or more buttons do not fit one row in this dialog, so they
          stand in ONE column, each the full width (WS-OB GD-5a repair).
          Task 6341: one height and one radius for each act, and one clear
          order. The main act, then the second acts, then the quiet way out.
          No icon on an act, and none on the dialog: type leads (Ishaan). */}
      <div className="flex flex-col gap-3">
        {canConnect && (
          <Link href={CONNECT_EMAIL_HREF} onClick={onDone} className="block">
            <Button size="lg" className="h-11! w-full">
              Connect my email
            </Button>
          </Link>
        )}
        <Link href="/settings/organization" onClick={onDone} className="block">
          <Button size="lg" variant={canConnect ? "secondary" : "primary"} className="h-11! w-full">
            Invite my team
          </Button>
        </Link>
        {onTour ? (
          <Button size="lg" variant="secondary" className="h-11! w-full" onClick={onTour}>
            Show me around
          </Button>
        ) : null}
        <Button size="lg" variant="text" className="h-11! w-full" onClick={onDone}>
          Look around first
        </Button>
      </div>
    </div>
  );
}

function WelcomeDialogInner() {
  const params = useSearchParams();
  // Task 6341: the brand is fixed for a build. Each Aroh-only step below reads it.
  const aroh = arohLook();
  // OB-0: a way out sets `dismissed` first, so the dialog never waits on the
  // address to change.
  const [dismissed, setDismissed] = useState(false);
  const newOrg = !dismissed && params?.get(WELCOME_PARAM) === WELCOME_NEW_ORG;
  // Read once, as the sidebar reads it: the dev override must not flip.
  const [navOn] = useState(() => shellNavOn());
  // WS-62 CF-2: with the chat-first flag on, a phone skips step 2. It has
  // no sidebar to choose apps for (`chat_first_surface.md` §4.7).
  const [chatFirst] = useState(() => chatFirstOn());
  const { isMobile } = useViewMode();
  // OB-4: one dialog on a first visit, where My Day draws the Get started card.
  const [one] = useState(() => oneWelcome({ navOn, myDay: myDayOn(), card: getStartedCardOn() }));
  // The founder's own step stays in an Aroh build, and wherever the card is off.
  const founderStep = !one || aroh;
  const shell = useShellPrefs();
  // GD-5a: "Show me around" shows only while `GUIDE_ORGS` holds the org.
  const tourOn = useGuideAllowed();
  const { access, loading } = useAccess();
  const sections = visibleSections(loading ? null : access.features, access.is_admin);
  const modeAsking = useModeQuestionPending();

  // ── When the question shows ─────────────────────────────────────────────
  // Only on the SERVER's "never asked" (`fresh`), never on the browser copy,
  // which may be out of date. `asking` latches: an answer shows at once
  // (`saveShellPrefs` is optimistic), and the live value then reads
  // "answered" while the founder's welcome still has a step to show. The
  // page latch (`askedInThisPage`) stops a remount from asking twice.
  const neverAsked = navOn && shell.enabled && shell.fresh !== undefined && shell.fresh.answered === null;
  const [asking, setAsking] = useState(false);
  const [reopened, setReopened] = useState(false);
  const [handled, setHandled] = useState(false);
  // Task 6341 (Ishaan, 2026-12-15): on Aroh a new company's owner is never
  // asked "What will you do most here?". Connecting email is the first win,
  // so the owner gets the "Run the company" layout and goes straight to the
  // welcome. The layout can still change from "Change my layout". The
  // default brand still asks.
  const autoFounder = newOrg && aroh && neverAsked;
  if (neverAsked && !autoFounder && !asking && !handled && !askedInThisPage()) setAsking(true);
  useEffect(() => {
    if (asking) markAsked();
  }, [asking]);
  const [step, setStep] = useState<"ask" | "apps" | "invite">("ask");
  // Step 2: the answer, the ticks it started with, and the ticks now.
  const [chosen, setChosen] = useState<PresetId | null>(null);
  const [defaults, setDefaults] = useState<readonly string[]>([]);
  const [ticks, setTicks] = useState<ReadonlySet<string>>(new Set());
  // The answer to focus when step 1 shows again ("Back").
  const [refocus, setRefocus] = useState<PresetId | null>(null);
  const toast = useToast();

  // "Change my layout" in the account menu asks again.
  useEffect(() => {
    const onChange = () => {
      setStep("ask");
      setReopened(true);
    };
    window.addEventListener(CHANGE_LAYOUT, onChange);
    return () => window.removeEventListener(CHANGE_LAYOUT, onChange);
  }, []);

  // ⚠️ Only once access has resolved. Before that `sections` is empty, so
  // step 2 would list no app, and "Done" would save `pins: []`.
  const questionOpen = layoutQuestionOpen({ navOn, asking, reopened, step, accessLoading: loading });
  // The founder's welcome: after the question, or alone when there is none.
  // It waits for the layout read, or it would show first and then give way
  // to the question it should follow.
  const inviteOpen =
    newOrg &&
    founderStep &&
    !questionOpen &&
    !(navOn && shell.loading) &&
    // Task 6341, Aroh only: wait for access, so the main act ("Connect my
    // email" or "Invite my team") never changes under the cursor.
    !(aroh && loading) &&
    (step === "invite" || !(asking || reopened));
  // CF-2: the chat-first landing and the nudge wait while either is open.
  useEffect(() => {
    setWelcomeOpen(questionOpen || inviteOpen);
    return () => setWelcomeOpen(false);
  }, [questionOpen, inviteOpen]);

  // OB-4: a founder who was asked before gets no dialog here, so nothing would
  // take the mark out of the address.
  const markLeft = newOrg && !founderStep && !loading && !shell.loading && !asking && !reopened;
  useEffect(() => {
    if (markLeft) window.history.replaceState(null, "", withoutWelcome(window.location.href, WELCOME_PARAM));
  }, [markLeft]);

  // "Back" puts the focus on the answer the member chose. The dialog stays
  // open, so its own first focus does not run again.
  useEffect(() => {
    if (step !== "ask" || !refocus) return;
    document.querySelector<HTMLElement>(`[data-answer="${refocus}"]`)?.focus();
  }, [step, refocus]);

  // Step 2 opens with the focus on its first tick. The answer that had the
  // focus is gone, and the header's Close must not take it.
  useEffect(() => {
    if (step !== "apps") return;
    document.querySelector<HTMLElement>('[data-testid="layout-apps"] input')?.focus();
  }, [step]);

  const router = useRouter();
  const pathname = usePathname();
  const close = () => {
    setAsking(false);
    setReopened(false);
    setHandled(true);
    setStep("ask");
    if (newOrg) {
      setDismissed(true);
      window.history.replaceState(null, "", withoutWelcome(window.location.href, WELCOME_PARAM));
    }
  };
  const next = () => (newOrg && founderStep ? setStep("invite") : close());
  const again = reopened && !asking;
  const noAppsStep = skipsAppsStep({ chatFirst, phone: isMobile, one, again });

  /**
   * ⚠️ Every way out closes FIRST, and the write follows (round 2). A write
   * that fails must never hold the member in the question: the dialog is
   * already gone, the choice stays for this page (`keep`), and one toast
   * says what happened. The server still holds "never asked", so a later
   * visit asks again. That is the honest answer to a write that did not land.
   */
  const save = (value: Parameters<typeof saveShellPrefs>[0], askedAgain: boolean) => {
    void saveShellPrefs(value, { keep: true }).catch(() => {
      toast.show({
        key: "shell-layout-save",
        variant: "error",
        title: askedAgain
          ? "Couldn't save your layout. It shows until you reload."
          : "Couldn't save that. We'll ask again next time.",
      });
    });
  };

  // ONE write: the answer, its preset, the stars and what the member saw.
  // ⚠️ The layout only. The nudge mark (`chat_first_message_at`, CF-2) is
  // null here, `saveShellPrefs` leaves a null mark out of the body, and the
  // server keeps the stored one for a key the body omits (`routes/admin/me.py`).
  const finish = (shown: Iterable<string>, preset: PresetId | null = chosen) => {
    if (!preset) return;
    const askedAgain = again;
    const stars = starsToSave(shown, sections, shell.layout);
    next();
    // The nudge mark rides along from the server's answer, so the optimistic
    // copy never reads null and the bubble never flashes (review of #1206).
    save(
      { ...EMPTY_SHELL, preset, answered: "answered", ...stars, chat_first_message_at: shell.fresh?.chat_first_message_at ?? null },
      askedAgain,
    );
  };
  // An answer goes to step 2, and saves nothing yet. Asked again with the
  // same answer, the ticks are the member's current stars. Otherwise they
  // are the answer's defaults. On a phone with the chat-first flag on there
  // is no step 2: the answer writes those stars at once (CF-2). A first visit
  // with one dialog does the same on each screen (OB-4).
  const answer = (preset: PresetId) => {
    const same = again && shell.stored?.answered === "answered" && shell.stored.preset === preset;
    const current = starredHrefs(shell.layout, sections);
    const start = same
      ? starrableHeld(sections)
          .map((p) => p.href)
          .filter((h) => current === null || current.has(h))
      : answerStars(presetById(preset)!, sections);
    setChosen(preset);
    if (noAppsStep) {
      finish(start, preset);
      return;
    }
    setDefaults(start);
    setTicks(new Set(start));
    setStep("apps");
  };
  const done = () => finish(ticks);
  // Task 6341: the Aroh founder's layout is saved once, with no question.
  useEffect(() => {
    if (!autoFounder || handled || loading) return;
    setHandled(true);
    finish(answerStars(presetById("founder")!, sections), "founder");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoFounder, handled, loading]);
  // On a first visit the X and Escape on step 2 keep the answer, with the
  // ticks it started with. Asked again, they change nothing.
  const leaveApps = () => (again ? close() : finish(defaults));
  // Back puts the focus on the answer the member chose.
  const back = () => {
    setStep("ask");
    if (chosen) setRefocus(chosen);
  };
  const tick = (href: string) =>
    setTicks((prev) => {
      const out = new Set(prev);
      if (out.has(href)) out.delete(href);
      else out.add(href);
      return out;
    });

  // "Skip for now" is a choice, stored, so the member is not asked again.
  // It stores no stars, so every app shows. A star the member set in All
  // apps before they answered keeps its place.
  const skip = () => {
    next();
    save({ ...EMPTY_SHELL, ...shell.stored, answered: "skipped" }, false);
  };
  // Asked again from the menu, the way out keeps the layout as it is. On a
  // first visit, Escape, the header's X and "Skip for now" are all a skip.
  const dismiss = () => (again ? close() : skip());
  // GD-5b: the same way out as "Skip for now", then the tour. The guide holds
  // the start until this dialog is gone (`setWelcomeOpen`). Stop 4 rings My
  // Day, which lives on `/` only. A first visit can open on a deep link, so
  // from any other page the member goes there first (`TOUR_HREF`, F4).
  const skipToTour = () => {
    skip();
    if (pathname === "/") startGuide(TOUR_GUIDE_ID, "welcome");
    else router.push(TOUR_HREF);
  };

  const current = reopened ? shell.layout.preset.id : null;
  // ⚠️ Focus an answer, never the header's Close button: Enter there would
  // skip the question (the trap `AppLauncher` records). Asked again, the
  // member's current preset; on a first visit, the first answer.
  const focusPreset = refocus ?? current ?? ANSWERS[0].preset;
  // `Button` takes no ref, so the dialog finds the answer by its mark. A
  // miss falls back to the default (`null`).
  const focusAnswer = () =>
    document.querySelector<HTMLElement>(`[data-answer="${focusPreset}"]`) ?? null;

  // THEME-1 (task 4966): the "Light or dark?" question goes first. This
  // dialog waits while it is held for the server read, or open, so two
  // dialogs never stack.
  if (modeAsking) return null;

  if (questionOpen) {
    const apps = step === "apps";
    const intro = "Tell us how you work, and we'll set up your sidebar.";
    // OB-4: the first visit greets by the company name, and asks the one question.
    const greets = one && !again;
    return (
      <Modal
        open
        onClose={apps ? leaveApps : dismiss}
        title={
          apps ? (
            APPS_STEP
          ) : greets ? (
            // The kit cuts a long title. A company name wraps instead.
            <span className="whitespace-normal break-words">
              {welcomeTitle(access.organization?.display_name, productName())}
            </span>
          ) : (
            QUESTION
          )
        }
        description={
          apps
            ? "A ticked app shows in your sidebar, under its own category."
            : greets
              ? `${QUESTION} Your answer sets up your sidebar, and you can change it later.`
            : newOrg
              ? `${aroh ? "Your company is ready" : "Your organization is ready"}, and you are its owner. ${intro}`
              : `${intro} It changes the layout only, never what you can open.`
        }
        icon="Sparkles"
        size="md"
        initialFocus={focusAnswer}
      >
        {apps ? (
          <div className="flex flex-col gap-4 p-4" data-testid="layout-apps">
            <div className="flex max-h-[50vh] flex-col gap-4 overflow-y-auto">
              {appChoices(sections).map((g) => (
                <fieldset key={g.id} data-apps-group={g.id}>
                  <legend className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                    {g.label}
                  </legend>
                  <ul className="grid grid-cols-1 gap-0.5 sm:grid-cols-2">
                    {g.items.map((p) => (
                      <li key={p.href}>
                        <label className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-secondary">
                          <Checkbox checked={ticks.has(p.href)} onChange={() => tick(p.href)} />
                          <Icon name={p.icon} size={15} className="shrink-0 text-muted-foreground" />
                          <span className="text-sm text-foreground">{p.label}</span>
                        </label>
                      </li>
                    ))}
                  </ul>
                </fieldset>
              ))}
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground" data-testid="layout-apps-later">
              You can change this any time. Star apps in{" "}
              <strong className="font-medium text-foreground">All apps</strong> (use{" "}
              <strong className="font-medium text-foreground">+ Add apps</strong> at the bottom of your sidebar), or
              use <strong className="font-medium text-foreground">Change my layout</strong> in your account menu.
            </p>
            <div className="flex justify-between gap-2">
              <Button variant="ghost" onClick={back}>
                Back
              </Button>
              <Button onClick={done}>Done</Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-3 p-4" data-testid="layout-question">
            <ul className="flex flex-col gap-2">
              {ANSWERS.map((a) => {
                const names = presetExtras(presetById(a.preset)!, sections).map((p) => p.label);
                return (
                  <li key={a.preset}>
                    <Button
                      variant="secondary"
                      size="none"
                      layout="flex items-center"
                      selected={current === a.preset}
                      onClick={() => answer(a.preset)}
                      className="w-full gap-3 px-3 py-2.5 text-left"
                      data-answer={a.preset}
                    >
                      <Icon name={a.icon} size={16} className="shrink-0 text-muted-foreground" />
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-medium text-foreground">{a.label}</span>
                        <span className="block text-xs text-muted-foreground">
                          {names.length > 0
                            ? `Your Personal Center, plus ${listWords(names)}`
                            : "Your Personal Center apps"}
                        </span>
                      </span>
                    </Button>
                  </li>
                );
              })}
            </ul>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={dismiss}>
                {again ? "Keep my layout" : "Skip for now"}
              </Button>
              {offersTour({ tourOn, greets, founderNext: newOrg && founderStep }) ? (
                <Button variant="secondary" onClick={skipToTour}>
                  Show me around
                </Button>
              ) : null}
            </div>
          </div>
        )}
      </Modal>
    );
  }

  // Task 6341: an Aroh build has its own title and lead, and its acts lead to
  // "Connect my email". With the onboarding frame, `rf-frame` on the popup
  // gives the acts their colours and the title and lead their type
  // (`globals.css`, "the founder's welcome"). The default brand keeps the
  // dialog as it was.
  const inFrame = welcomeInFrame();
  return (
    <Modal
      open={inviteOpen}
      onClose={close}
      title={
        aroh
          ? inFrame
            ? <span className="rf-display">{NEW_COMPANY_TITLE}</span>
            : NEW_COMPANY_TITLE
          : "Your organization is ready"
      }
      description={
        aroh
          ? inFrame
            ? <span className="rf-lead">{newCompanyLead()}</span>
            : newCompanyLead()
          : "You're signed in as its owner — everything you see here is yours to set up."
      }
      icon={aroh ? undefined : "Sparkles"}
      size="sm"
      className={inFrame ? "rf-frame" : undefined}
    >
      {/* The Modal primitive renders children bare — every consumer pads its
          own body (owner report 2026-08-24: this one didn't, and the text sat
          flush against the dialog edges). */}
      <InviteBody
        onDone={close}
        // Aroh only: the first win needs the Email app. A member who cannot
        // open it gets "Invite my team" as the main act, and never a door that
        // refuses. The default brand's body does not read it.
        canConnect={!loading && canSeePath(access, "/email")}
        // GD-5a: only with the guide's switch on for the org. The same
        // instant close as "Explore on my own first" (OB-0), then the tour.
        onTour={
          tourOn
            ? () => {
                close();
                startGuide(TOUR_GUIDE_ID, "welcome");
              }
            : undefined
        }
      />
    </Modal>
  );
}

export default function WelcomeDialog() {
  return (
    <Suspense fallback={null}>
      <WelcomeDialogInner />
    </Suspense>
  );
}
