"use client";

/**
 * The Aroh Home at `/` (AROH-10e, Metorite task 6049, `aroh_look.md` §8.2).
 * Only a build with `BRAND=aroh` renders it (`app/page.tsx` reads `brand()`).
 * A Metorite build never mounts this file.
 *
 * Top to bottom (decisions 3, 6 and 8 of the spec):
 *
 * 1. **The full welcome banner.** "Welcome back," then the first name, large
 *    and bold, then one line, then a short emerald rule. Waves fill the right
 *    side and fade out under the text. They drift slowly, and they stop for a
 *    member who asked for less motion (`globals.css`, the `ah-` section).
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
 * No colour lives here. Every wave stop and every surface takes a token in
 * the `ah-` section of `globals.css`. The pure rules are in `arohHome.ts`.
 * Fences: `arohHome.test.ts` and `arohHomePage.test.ts`.
 */
import Link from "next/link";
import { useSession } from "next-auth/react";
import { useEffect, useId, useState } from "react";

import TodayCard, { useTodayItems } from "@/app/calendar/components/TodayCard";
import { UndoToast } from "@/app/tasks/components/UndoToast";
import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { useActivityRows } from "@/hooks/useActiveSessions";
import { shouldPollWorkspace } from "@/lib/access";
import { wantLiveSteps } from "@/lib/liveRuns";
import { visibleSections, type NavPane, type NavSection } from "@/lib/nav";
import { CHAT_HREF } from "@/lib/runActivity";
import { useAssistantProfileEnabled } from "@/lib/useAssistantProfileEnabled";
import { useCachedResource } from "@/lib/useCachedResource";

import { ActivityList, useHeldHrefs } from "./ActivityControl";
import { ADDRESS_KEY, fetchAddressName } from "./addressName";
import { LAUNCHER_ROW, launcherNote, launcherSections, launcherShown, welcomeName } from "./arohHome";
import { openAssistant } from "./assistant";
import { shellChatOn } from "./chatFlag";
import { HomeCard } from "./HomeCard";
import { cardsFor, seesApprovals } from "./myDay";
import { NeedsList, useNeedsYou } from "./NeedsYouCard";
import { useMinute } from "./useMinute";

/** The one stroke weight of the Aroh icons (`aroh_look.md` §6). */
const STROKE = 1.75;

/** How often the relative times of the agent rows move. */
const TICK_MS = 30_000;

export default function ArohHome() {
  const { access, loading } = useAccess();
  const { data: session } = useSession();
  const now = useMinute();
  // The name the assistant calls the member (`addressName.ts`). Off, loading
  // or failed, the banner keeps the first word of the session name.
  const profileOn = useAssistantProfileEnabled();
  const address = useCachedResource<string>(profileOn ? ADDRESS_KEY : null, () => fetchAddressName());
  const name = welcomeName(address.data, session?.user?.name);

  const cards = cardsFor(loading ? [] : access.features, access.is_admin);
  const needs = useNeedsYou(!loading && cards.needs, seesApprovals(access.features, access.is_admin));
  const today = useTodayItems(!loading && cards.today, now);
  const sections = launcherSections(visibleSections(loading ? null : access.features, access.is_admin));
  // A member with no grant at all gets one card that explains itself.
  const none = !loading && sections.length === 0 && !cards.needs && !cards.today;

  return (
    <div className="ah-home" data-testid="aroh-home">
      <div className="ah-page">
        <ArohBanner name={name} />

        {loading ? (
          <div className="ah-section" aria-hidden>
            <Skeleton className="h-6 w-40" />
            <div className="ah-work">
              <Skeleton className="ah-work-main h-64 w-full rounded-2xl" />
              <Skeleton className="h-64 w-full rounded-2xl" />
            </div>
          </div>
        ) : none ? (
          <div className="ah-section">
            <div className="ah-empty">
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
          <>
            {/* ── Needs you: the work first (decision 3) ───────────────────── */}
            <section className="ah-section" aria-labelledby="ah-needs-title" data-testid="aroh-needs">
              <div className="ah-section-head">
                <h2 id="ah-needs-title" className="ah-section-title">
                  Needs you
                </h2>
              </div>
              <div className="ah-work" data-solo={cards.needs ? undefined : ""}>
                {cards.needs ? (
                  <HomeCard title="Waiting on you" icon="Bell" testId="needs-you" className="ah-work-main">
                    <NeedsList needs={needs} now={now} />
                  </HomeCard>
                ) : null}
                <div className="ah-work-side">
                  {cards.today ? <TodayCard today={today} now={now} /> : null}
                  <AgentActivityCard />
                </div>
              </div>
            </section>

            {/* ── The launcher: discovery below the work ───────────────────── */}
            {sections.map((section) => (
              <LauncherSection key={section.id} section={section} />
            ))}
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
 * name are two lines of one sentence. The waves are decoration, so they are
 * hidden from a screen reader, and the text never sits on their strong part.
 */
function ArohBanner({ name }: { name: string | null }) {
  return (
    <section className="ah-banner" data-testid="aroh-banner">
      <ArohWaves />
      <div className="ah-banner-text">
        <h1 className="ah-banner-title">
          <span className="ah-banner-hello">{name ? "Welcome back," : "Welcome back"}</span>
          {name ? <span className="ah-banner-name">{name}</span> : null}
        </h1>
        <p className="ah-banner-lead">Your personal apps, your team&apos;s work, and the agents doing it.</p>
        <span className="ah-banner-rule" aria-hidden="true" />
      </div>
    </section>
  );
}

/**
 * The waves of the banner: three ribbons and their bright edges, from the
 * right. Each layer drifts on its own slow loop (`ah-drift-*`, 26 s or more).
 * The gradient ids come from `useId`, so two copies on one page never share
 * one. The stops carry classes, and `globals.css` gives each its token.
 */
function ArohWaves() {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const back = `ah-wave-back-${id}`;
  const crest = `ah-wave-crest-${id}`;
  const front = `ah-wave-front-${id}`;
  const edge = `ah-wave-edge-${id}`;
  return (
    <div className="ah-banner-waves" aria-hidden="true">
      <svg viewBox="0 0 800 240" preserveAspectRatio="xMaxYMid slice" focusable="false">
        <defs>
          <linearGradient id={back} x1="0" y1="0" x2="1" y2="0.35">
            <stop offset="0" className="ah-stop-soft" stopOpacity="0" />
            <stop offset="0.55" className="ah-stop-soft" stopOpacity="0.9" />
            <stop offset="1" className="ah-stop-mid" stopOpacity="0.95" />
          </linearGradient>
          <linearGradient id={crest} x1="0" y1="1" x2="1" y2="0">
            <stop offset="0" className="ah-stop-mid" stopOpacity="0" />
            <stop offset="0.45" className="ah-stop-mid" stopOpacity="0.85" />
            <stop offset="1" className="ah-stop-strong" stopOpacity="0.95" />
          </linearGradient>
          <linearGradient id={front} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" className="ah-stop-mid" stopOpacity="0" />
            <stop offset="0.6" className="ah-stop-strong" stopOpacity="0.55" />
            <stop offset="1" className="ah-stop-deep" stopOpacity="0.9" />
          </linearGradient>
          <linearGradient id={edge} x1="0" y1="1" x2="1" y2="0">
            <stop offset="0" className="ah-stop-glint" stopOpacity="0" />
            <stop offset="0.5" className="ah-stop-glint" stopOpacity="0.9" />
            <stop offset="1" className="ah-stop-glint" stopOpacity="0.25" />
          </linearGradient>
        </defs>
        {/* The far hill: a wide, soft mass behind the ribbons. */}
        <g className="ah-wave ah-wave-a">
          <path d="M860 -20 L560 -20 C500 40 470 120 380 180 C330 214 280 236 220 260 L860 260 Z" fill={`url(#${back})`} />
        </g>
        {/* The crest: the bright ribbon that sweeps from the top right. */}
        <g className="ah-wave ah-wave-b">
          <path
            d="M860 6 C740 14 668 78 600 128 C520 186 440 214 330 262 L560 262 C640 232 700 186 752 138 C796 98 830 78 860 70 Z"
            fill={`url(#${crest})`}
          />
          <path
            d="M860 6 C740 14 668 78 600 128 C520 186 440 214 330 262"
            fill="none"
            stroke={`url(#${edge})`}
            strokeWidth="1.25"
            vectorEffect="non-scaling-stroke"
          />
          <path
            d="M860 34 C760 44 700 96 640 140 C566 194 500 222 410 262"
            fill="none"
            stroke={`url(#${edge})`}
            strokeWidth="0.75"
            strokeOpacity="0.6"
            vectorEffect="non-scaling-stroke"
          />
        </g>
        {/* The near swell: the deep tone at the lower right. */}
        <g className="ah-wave ah-wave-c">
          <path d="M860 118 C790 126 730 176 670 212 C636 232 600 248 560 262 L860 262 Z" fill={`url(#${front})`} />
          <path
            d="M860 118 C790 126 730 176 670 212 C636 232 600 248 560 262"
            fill="none"
            stroke={`url(#${edge})`}
            strokeWidth="1"
            strokeOpacity="0.7"
            vectorEffect="non-scaling-stroke"
          />
        </g>
      </svg>
    </div>
  );
}

/**
 * The agent runs: the ones that wait on the member, the ones that work, and
 * the ones that left a new reply. It is the list of the shell's activity
 * panel (`ActivityList`), so the two cannot drift. A row opens its chat.
 */
function AgentActivityCard() {
  const { access, loading } = useAccess();
  const rows = useActivityRows(shouldPollWorkspace(access, loading));
  const heldHrefs = useHeldHrefs();
  const [chatOn] = useState(() => shellChatOn());
  const [nowMs, setNowMs] = useState(() => Date.now());
  const shown = rows.length > 0;

  // The run steps and the clock, only while the card shows a row.
  useEffect(() => {
    if (!shown) return;
    const release = wantLiveSteps();
    const timer = setInterval(() => setNowMs(Date.now()), TICK_MS);
    return () => {
      release();
      clearInterval(timer);
    };
  }, [shown]);

  return (
    <HomeCard
      title="Agent activity"
      icon="Sparkles"
      testId="aroh-agents"
      link={heldHrefs.has(CHAT_HREF) ? { href: CHAT_HREF, label: "Open Chat" } : undefined}
    >
      <ActivityList
        rows={rows}
        now={nowMs}
        visibleHrefs={heldHrefs}
        onOpenChat={chatOn ? (row) => openAssistant({ sessionId: row.threadId }) : undefined}
      />
    </HomeCard>
  );
}

/**
 * One section of the launcher. Personal Center and Apps are card grids, one
 * row of four at desktop width. AI Studio (`sub`) is a row of wide cards with
 * a soft shape on the right half.
 */
function LauncherSection({ section }: { section: NavSection }) {
  const [expanded, setExpanded] = useState(false);
  const titleId = `ah-launch-${section.id}`;
  const { items, hidden } = launcherShown(section.items, expanded || Boolean(section.sub));
  const more = section.items.length > LAUNCHER_ROW && !section.sub;
  return (
    <section className="ah-section" aria-labelledby={titleId} data-launcher={section.id}>
      <div className="ah-section-head">
        <h2 id={titleId} className="ah-section-title">
          {section.label}
        </h2>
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
        {items.map((pane, index) => (
          <li key={pane.href}>
            {section.sub ? <WideCard pane={pane} shape={index % 2 === 0 ? "lines" : "ribbon"} /> : <AppCard pane={pane} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** One app: an emerald icon tile, the name, one line, and a round arrow. */
function AppCard({ pane }: { pane: NavPane }) {
  return (
    <Link href={pane.href} className="ah-app cc-link" data-app-card={pane.href}>
      <span className="ah-tile" aria-hidden="true">
        <Icon name={pane.icon} size={22} strokeWidth={STROKE} />
      </span>
      <span className="ah-app-body">
        <span className="ah-app-title">{pane.label}</span>
        <span className="ah-app-note">{launcherNote(pane)}</span>
      </span>
      <span className="ah-arrow" aria-hidden="true">
        <Icon name="ChevronRight" size={16} strokeWidth={STROKE} />
      </span>
    </Link>
  );
}

/** One AI Studio card: wide, with a soft shape on the right half. */
function WideCard({ pane, shape }: { pane: NavPane; shape: "lines" | "ribbon" }) {
  return (
    <Link href={pane.href} className="ah-wide cc-link" data-app-card={pane.href}>
      <WideShape shape={shape} />
      <span className="ah-tile ah-tile-lg" aria-hidden="true">
        <Icon name={pane.icon} size={24} strokeWidth={STROKE} />
      </span>
      <span className="ah-app-body">
        <span className="ah-app-title">{pane.label}</span>
        <span className="ah-app-note">{launcherNote(pane)}</span>
      </span>
      <span className="ah-arrow" aria-hidden="true">
        <Icon name="ChevronRight" size={16} strokeWidth={STROKE} />
      </span>
    </Link>
  );
}

/** The decoration of a wide card. It never moves, and it is not content. */
function WideShape({ shape }: { shape: "lines" | "ribbon" }) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const fill = `ah-shape-${id}`;
  return (
    <span className="ah-wide-shape" aria-hidden="true">
      <svg viewBox="0 0 400 80" preserveAspectRatio="xMaxYMid slice" focusable="false">
        <defs>
          <linearGradient id={fill} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" className="ah-stop-mid" stopOpacity="0" />
            <stop offset="0.6" className="ah-stop-mid" stopOpacity="0.7" />
            <stop offset="1" className="ah-stop-strong" stopOpacity="0.85" />
          </linearGradient>
        </defs>
        {shape === "lines" ? (
          <g fill="none" stroke={`url(#${fill})`} strokeWidth="1" vectorEffect="non-scaling-stroke">
            {[0, 1, 2, 3, 4, 5, 6].map((n) => (
              <path
                key={n}
                d={`M120 ${46 + n * 3} C190 ${20 + n * 5} 240 ${70 - n * 4} 300 ${44 + n * 2} C340 ${28 + n * 3} 370 ${22 + n * 4} 410 ${30 + n * 5}`}
                strokeOpacity={0.9 - n * 0.09}
              />
            ))}
          </g>
        ) : (
          <g>
            <path d="M410 -6 C350 2 320 34 280 52 C240 70 200 76 150 92 L410 92 Z" fill={`url(#${fill})`} fillOpacity="0.55" />
            <path d="M410 28 C366 34 340 58 300 72 C280 80 262 86 240 92 L410 92 Z" fill={`url(#${fill})`} fillOpacity="0.8" />
          </g>
        )}
      </svg>
    </span>
  );
}
