"use client";

/**
 * The Aroh Home at `/` (AROH-10e, Metorite task 6049, `aroh_look.md` §8.2).
 * Only a build with `BRAND=aroh` renders it (`app/page.tsx` reads `arohLook()`).
 * A Metorite build never mounts this file.
 *
 * Top to bottom (decisions 3, 6 and 8 of the spec):
 *
 * 1. **The full welcome banner.** "Welcome back," then the first name, large
 *    and bold, then one line, then a short emerald rule. Waves fill the right
 *    side and fade out under the text. They drift slowly, and they stop for a
 *    member who asked for less motion (`.aroh-banner`, the brand layer).
 * 2. **Needs you.** The work first: what waits on the member (approvals among
 *    them), today's plan, and the agent runs.
 * 3. **The app launcher.** The cards of Personal Center, Apps and AI Studio.
 *    Home holds no Admin section (`launcherSections`).
 *
 * The page adds no store and no route. Each part reads the seam that My Day
 * and the shell bell read: `useNeedsYou` and `NeedsList` (the needs feed, and
 * the approvals API behind it), `useTodayItems` and `TodayCard` (the one task
 * store, through the lens), `useActivityRows` and `ActivityList` (the run
 * store). The launcher reads `visibleSections`, the sidebar's own filter.
 *
 * No colour and no gradient lives here. The look is the classes of the brand
 * layer (AROH-10b): `aroh-banner`, `aroh-card`, `aroh-card-glow`,
 * `aroh-card-wave`, `aroh-icon-tile`, `aroh-lift` and `aroh-page-in`. The
 * `ah-` section of `globals.css` holds the layout only: the grid, the sizes
 * and the space. The pure rules are in `arohHome.ts`.
 * Fences: `arohHome.test.ts` and `arohHomePage.test.ts`.
 */
import Link from "next/link";
import { useSession } from "next-auth/react";
import { useState } from "react";

import TodayCard, { useTodayItems } from "@/app/calendar/components/TodayCard";
import { UndoToast } from "@/app/tasks/components/UndoToast";
import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { useActivityRows } from "@/hooks/useActiveSessions";
import { shouldPollWorkspace } from "@/lib/access";
import { visibleSections, type NavPane, type NavSection } from "@/lib/nav";
import { CHAT_HREF } from "@/lib/runActivity";
import { useAssistantProfileEnabled } from "@/lib/useAssistantProfileEnabled";
import { useCachedResource } from "@/lib/useCachedResource";

import { ActivityList } from "./ActivityControl";
import { ADDRESS_KEY, fetchAddressName } from "./addressName";
import { useActivityListProps } from "./AiWaitingCard";
import { holdsNoApp, LAUNCHER_ROW, launcherNote, launcherSections, launcherShown, welcomeName } from "./arohHome";
import { HomeCard } from "./HomeCard";
import { cardsFor, seesApprovals } from "./myDay";
import { NeedsList, useNeedsYou } from "./NeedsYouCard";
import { useMinute } from "./useMinute";

/** The one stroke weight of the Aroh icons (`aroh_look.md` §6). */
const STROKE = 1.75;

/** A card of the look: the surface, the soft glow, and the 2 px lift of a link. */
const CARD = "aroh-card aroh-card-glow";
const LINK_CARD = `${CARD} aroh-lift cc-link`;

export default function ArohHome() {
  const { access, loading } = useAccess();
  const { data: session, status } = useSession();
  const now = useMinute();
  // The name the assistant calls the member (`addressName.ts`). Off, loading
  // or failed, the banner keeps the first word of the session name.
  const profileOn = useAssistantProfileEnabled();
  const address = useCachedResource<string>(profileOn ? ADDRESS_KEY : null, () => fetchAddressName());
  const name = welcomeName(address.data, session?.user?.name);

  const cards = cardsFor(loading ? [] : access.features, access.is_admin);
  const needs = useNeedsYou(!loading && cards.needs, seesApprovals(access.features, access.is_admin));
  const today = useTodayItems(!loading && cards.today, now);
  const visible = visibleSections(loading ? null : access.features, access.is_admin);
  const sections = launcherSections(visible);
  // A member with no grant at all gets one card that explains itself, in the
  // place of "Needs you". The launcher still shows what every member holds.
  // The test reads the sidebar's own list, Admin too: a grant that opens only
  // an Admin app is still a grant.
  const none = !loading && !cards.needs && !cards.today && holdsNoApp(visible);
  // The name is not known yet: the session loads, or the chosen name does.
  const namePending = status === "loading" || (!name && profileOn && address.loading);

  return (
    <div className="ah-home" data-testid="aroh-home">
      <div className="ah-page aroh-page-in">
        <ArohBanner name={name} pending={namePending} />

        {loading ? (
          <div className="ah-section" aria-hidden>
            <Skeleton className="h-6 w-40" />
            <div className="ah-work">
              <Skeleton className="ah-work-main h-64 w-full rounded-2xl" />
              <Skeleton className="h-64 w-full rounded-2xl" />
            </div>
          </div>
        ) : (
          <>
            {none ? (
              <div className="ah-section">
                <div className={`ah-empty ${CARD}`}>
                  <div className="ah-empty-title">Nothing is enabled for your account yet</div>
                  <p className="ah-empty-text">
                    An organization admin grants access from Organisation → Members &amp; roles.{" "}
                    <Link href="/people/access" className="cc-link rounded-sm text-primary hover:underline">
                      See exactly what you can reach, and why
                    </Link>
                    .
                  </p>
                </div>
              </div>
            ) : (
              /* ── Needs you: the work first (decision 3) ─────────────────── */
              <section className="ah-section" aria-labelledby="ah-needs-title" data-testid="aroh-needs">
                <div className="ah-section-head">
                  <h2 id="ah-needs-title" className="ah-section-title">
                    Needs you
                  </h2>
                </div>
                <div className="ah-work" data-solo={cards.needs ? undefined : ""}>
                  {cards.needs ? (
                    <HomeCard title="Waiting on you" icon="Bell" testId="needs-you" className={`ah-work-main ${CARD}`} headingLevel={3}>
                      <NeedsList needs={needs} now={now} />
                    </HomeCard>
                  ) : null}
                  <div className="ah-work-side">
                    {cards.today ? <TodayCard today={today} now={now} className={CARD} headingLevel={3} /> : null}
                    <AgentActivityCard />
                  </div>
                </div>
              </section>
            )}

            {/* ── Your apps: discovery below the work. One landmark with a
                real heading (decision 23). The heading is for a screen reader
                and the outline: the three group titles below are what a
                sighted member reads, as in the mockups. */}
            <section className="ah-apps" aria-labelledby="ah-apps-title" data-testid="aroh-apps">
              <h2 id="ah-apps-title" className="sr-only">
                Your apps
              </h2>
              {sections.map((section) => (
                <LauncherSection key={section.id} section={section} />
              ))}
            </section>
          </>
        )}
      </div>
      {/* The store's own Undo for a done (D79), as My Day mounts it. */}
      {cards.needs ? <UndoToast /> : null}
    </div>
  );
}

/**
 * The banner. The heading is the page's one `<h1>`: "Welcome back," and the
 * name are two lines of one sentence. The waves are the picture of
 * `.aroh-banner` (a pseudo-element, so a screen reader never meets them), and
 * the text never sits on their strong part.
 *
 * `pending` is true while the session loads, on the server and at the first
 * client render, and while the chosen name loads for a member with no session
 * name. The banner then keeps the line of the name, empty, so it does not
 * grow and push the page down when the name arrives.
 */
function ArohBanner({ name, pending }: { name: string | null; pending: boolean }) {
  const named = Boolean(name) || pending;
  return (
    <section className="ah-banner aroh-banner" data-testid="aroh-banner">
      <div className="ah-banner-text">
        <h1 className="ah-banner-title">
          <span className="ah-banner-hello">{named ? "Welcome back," : "Welcome back"}</span>
          {/* The space is for a screen reader: the two spans are two lines of one sentence. */}
          {name ? " " : null}
          {name ? (
            <span className="ah-banner-name">{name}</span>
          ) : pending ? (
            <span className="ah-banner-name" aria-hidden="true" data-pending="">
              &nbsp;
            </span>
          ) : null}
        </h1>
        <p className="ah-banner-lead">Your personal apps, your team&apos;s work, and the agents doing it.</p>
        <span className="ah-banner-rule" aria-hidden="true" />
      </div>
    </section>
  );
}

/**
 * The agent runs: the ones that wait on the member, the ones that work, and
 * the ones that left a new reply. It is the list of the shell's activity
 * panel (`ActivityList`), with the wiring of My Day's group
 * (`useActivityListProps`), so the three cannot drift. A row opens its chat.
 */
function AgentActivityCard() {
  const { access, loading } = useAccess();
  const rows = useActivityRows(shouldPollWorkspace(access, loading));
  const list = useActivityListProps(rows.length > 0);
  return (
    <HomeCard
      title="Agent activity"
      icon="Sparkles"
      testId="aroh-agents"
      className={CARD}
      headingLevel={3}
      link={list.visibleHrefs.has(CHAT_HREF) ? { href: CHAT_HREF, label: "Open Chat" } : undefined}
    >
      <ActivityList rows={rows} {...list} />
    </HomeCard>
  );
}

/**
 * One section of the launcher. Personal Center and Apps are card grids, one
 * row of four at desktop width. AI Studio (`sub`) is a row of wide cards with
 * the soft wave of the look on the right half.
 */
function LauncherSection({ section }: { section: NavSection }) {
  const [expanded, setExpanded] = useState(false);
  const titleId = `ah-launch-${section.id}`;
  const { items, hidden } = launcherShown(section.items, expanded || Boolean(section.sub));
  const more = section.items.length > LAUNCHER_ROW && !section.sub;
  return (
    <div className="ah-section" role="group" aria-labelledby={titleId} data-launcher={section.id}>
      <div className="ah-section-head">
        <h3 id={titleId} className="ah-section-title">
          {section.label}
        </h3>
        {more ? (
          <Button
            variant="text"
            size="none"
            className="ah-view-all"
            aria-expanded={expanded}
            onClick={() => setExpanded((open) => !open)}
          >
            {expanded ? "Show less" : `View all ${hidden + items.length}`}
            <Icon name={expanded ? "ArrowUp" : "ArrowRight"} size={16} strokeWidth={STROKE} />
          </Button>
        ) : null}
      </div>
      <ul className={section.sub ? "ah-wide-grid" : "ah-app-grid"}>
        {items.map((pane) => (
          <li key={pane.href}>
            {section.sub ? <WideCard pane={pane} /> : <AppCard pane={pane} />}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One app: an emerald icon tile, the name, one line, and a round arrow. */
function AppCard({ pane }: { pane: NavPane }) {
  return (
    <Link href={pane.href} className={`ah-app ${LINK_CARD}`} data-app-card={pane.href}>
      <span className="ah-tile aroh-icon-tile" aria-hidden="true">
        <Icon name={pane.icon} size={24} strokeWidth={STROKE} weight="duotone" />
      </span>
      <span className="ah-app-body">
        <span className="ah-app-title">{pane.label}</span>
        {/* The space parts the name from the note in the link's accessible name. */}{" "}
        <span className="ah-app-note">{launcherNote(pane)}</span>
      </span>
      <span className="ah-arrow" aria-hidden="true">
        <Icon name="ChevronRight" size={16} strokeWidth={STROKE} />
      </span>
    </Link>
  );
}

/** One AI Studio card: wide, with the soft wave of the look on the right half. */
function WideCard({ pane }: { pane: NavPane }) {
  return (
    <Link href={pane.href} className={`ah-wide aroh-card-wave ${LINK_CARD}`} data-app-card={pane.href}>
      <span className="ah-tile ah-tile-lg aroh-icon-tile" aria-hidden="true">
        <Icon name={pane.icon} size={24} strokeWidth={STROKE} weight="duotone" />
      </span>
      <span className="ah-app-body">
        <span className="ah-app-title">{pane.label}</span>
        {/* The space parts the name from the note in the link's accessible name. */}{" "}
        <span className="ah-app-note">{launcherNote(pane)}</span>
      </span>
      <span className="ah-arrow" aria-hidden="true">
        <Icon name="ChevronRight" size={16} strokeWidth={STROKE} />
      </span>
    </Link>
  );
}
