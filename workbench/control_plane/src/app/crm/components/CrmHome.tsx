"use client";

/**
 * The CRM dashboard: the body of the CRM Home (AH-5, task 5136,
 * `navigation_shell.md` §4.6.9a, D253).
 *
 * AH-6 (task 5367, §4.6.9b): the route `/crm/home` draws the CRM page, and
 * that page shows this body in its canvas, beside the CRM rail
 * (`components/appHome/appHomeView.tsx`). So this file draws no app bar and
 * no layout of its own.
 *
 * The App Home frame (`components/appHome/`) on one read, `GET /crm/home`
 * (AH-4). One page to see the pipelines, the lists and the member's own
 * deals and follow-ups, and to choose where to go next.
 *
 * The reads (§4.6.3 rule 4, each through `useCachedResource`):
 *
 * - `GET /crm/home` feeds every region. Its key holds the member and the
 *   organization (`crmHomeKey`). `lib/crmHome.ts` maps it, and the page
 *   computes nothing.
 * - `GET /crm/mode` gives the CRM's names of its records (`useSourceLabels`,
 *   D238.6), the read that the CRM page shares.
 * - `GET /crm/views?entity=funnel` gives the pinned funnels (CRX 5e), for an
 *   org on `CRM_SAVED_FUNNELS_ORGS` only. Each tile then reads its own funnel.
 *
 * The gate (§4.6.6). The page draws only while `APP_HOME_ORGS` holds the org,
 * as the shell read says (`useAppHomeOn`). With the flag off, it reads
 * nothing and sends the member to `/crm`, so nothing a member sees changes.
 * A 404 `app_home_off` of the read sends the member to `/crm` too.
 *
 * "Open on" (§4.6.5) sits in the header, for the pane `/crm`.
 *
 * Each move from it changes the address through `pushView` (`lib/history.ts`),
 * as each view of the CRM does. The CRM page then shows the view of the new
 * address in its canvas (AH-6).
 */
import { useEffect, useState } from "react";
import { useSession } from "next-auth/react";

import { useAccess } from "@/components/AccessProvider";
import { hasCapability } from "@/lib/access";
import { AppHomeFrame, HomeOwn, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { OpenOnControl } from "@/components/appHome/OpenOnControl";
import { homeGate, regionError, type HomePlace, type RegionRead } from "@/components/appHome/model";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import type { OpenOnChoice } from "@/lib/nav";
import { chatScope } from "@/lib/sessions";
import { openOnOf, saveOpenOn, useAppHomeOn, useShellPrefs } from "@/lib/shell/shellPrefs";
import { useCachedResource } from "@/lib/useCachedResource";

import HomeFunnels from "./HomeFunnels";
import { NextStepsCards, SetupStartPanel } from "./SetupStart";
import { HomeStageBar } from "./HomeStageBar";
import { ADMIN_CAPABILITY, type CrmMode } from "../lib/connect";
import { pushView, replaceView } from "../lib/history";
import {
  ALL_PLACES_HREF,
  CRM_PANE,
  MY_DAY_HREF,
  NEW_DEAL_HREF,
  REPORTS_HREF,
  crmHomeKey,
  fetchCrmHome,
  homeNumbers,
  homeSentence,
  isEmptyCrm,
  isHomeOff,
  needsHasMore,
  needsRows,
  newDealLabel,
  placeTiles,
  placesFilledLines,
  recentEmpty,
  recentRows,
  type CrmHomeBody,
  type HomeRead,
  type HomeWords,
} from "../lib/crmHome";
import { useCompactMoney } from "../lib/useCompactMoney";
import { useSavedFunnelsFlag, useSourceLabels } from "../lib/useCrmMode";
import { viewLabel } from "../lib/views";

/** A region read from the one home read, with the rows that it maps to. */
function fromHome<T>(
  read: { body: CrmHomeBody | undefined; loading: boolean; error: string | null; refresh: () => void },
  map: (b: CrmHomeBody) => T[],
  what: string,
  hasMore?: (b: CrmHomeBody) => boolean,
): RegionRead<T> {
  return {
    data: read.body ? map(read.body) : undefined,
    loading: read.loading,
    error: read.error ? regionError(what) : null,
    hasMore: read.body && hasMore ? hasMore(read.body) : false,
    refresh: read.refresh,
  };
}

/** CRX 11b-1: how many records of each list name a place. */
function PlacesFilled({ lines }: { lines: ReadonlyArray<{ key: string; text: string }> }) {
  return (
    <HomeOwn title="Places filled">
      <ul data-home-places-filled="" className="flex min-w-0 flex-wrap gap-x-6 gap-y-1 rounded-xl border border-border bg-card px-3 py-2 text-sm text-foreground glass:border-transparent glass:bg-secondary">
        {lines.map((line) => (
          <li key={line.key} className="min-w-0 break-words">
            {line.text}
          </li>
        ))}
      </ul>
    </HomeOwn>
  );
}

export default function CrmHome() {
  const toast = useToast();
  const shell = useShellPrefs();
  const appHome = useAppHomeOn();
  const { access, loading: accessLoading } = useAccess();
  const { status } = useSession();
  const gate = homeGate({
    enabled: shell.enabled,
    answered: shell.answered,
    appHome,
    settling: accessLoading || status === "loading",
  });
  const on = gate === "on";
  const isAdmin = hasCapability(access, ADMIN_CAPABILITY);
  const memberScope = chatScope(access.email, access.organization?.id);
  const home = useCachedResource<HomeRead>(on ? crmHomeKey(memberScope) : null, () => fetchCrmHome());
  const labels = useSourceLabels(on);
  // CRX 5e: the member's pinned funnels. `GET /crm/mode` names the flag for a Native CRM only.
  const savedFunnels = useSavedFunnelsFlag(on);
  const money = useCompactMoney();
  // One "now" for each mount, so a relative time does not move on a render.
  const [now] = useState(() => Date.now());

  // With the flag off, the Home is not there: the CRM opens as before. The
  // read says so too, when the flag left the org after the shell read.
  const off = gate === "off" || isHomeOff(home.data);
  useEffect(() => {
    if (off) replaceView(CRM_PANE);
  }, [off]);

  const [openOn, setOpenOn] = useState<OpenOnChoice | null>(null);
  const openOnValue = openOn ?? openOnOf(shell.stored, CRM_PANE);
  const chooseOpenOn = (next: OpenOnChoice) => {
    setOpenOn(next);
    saveOpenOn(CRM_PANE, next).catch(() => {
      setOpenOn(null);
      toast.show({
        key: "crm-open-on",
        variant: "error",
        title: "Could not save where the CRM opens.",
        description: "Nothing changed. Try again.",
      });
    });
  };

  if (!on || off) {
    const label = off ? "Opening the CRM" : "Loading the CRM dashboard";
    return (
      <div role="status" aria-label={label}>
        <SkeletonRows count={3} label={label} />
      </div>
    );
  }

  const body = home.data && !isHomeOff(home.data) ? home.data : undefined;
  const read = { body, loading: home.loading, error: home.error, refresh: home.refresh };
  const words: HomeWords = { money, labels };
  const mode: CrmMode = body?.mode === "mirror" ? "mirror" : body?.mode === "native" ? "native" : null;
  const newDeal = newDealLabel(labels);
  const goNewDeal = () => pushView(NEW_DEAL_HREF);
  const empty = body ? isEmptyCrm(body) : false;
  // CRX 11b-1: no line without `places_filled` of the read (flag off, Mirror).
  const filled = body && !empty ? placesFilledLines(body, words) : [];
  const placesLine = filled.length ? <PlacesFilled lines={filled} /> : null;

  const props: AppHomeFrameProps = {
    header: {
      app: "CRM",
      sentence: body ? homeSentence(body, words) : undefined,
      loading: home.loading,
      error: home.error,
      // In Mirror mode a record is made in Zoho, so the CRM offers no New.
      job: mode === "mirror" ? undefined : { label: newDeal, icon: "Plus", onClick: goNewDeal },
      aside: <OpenOnControl appLabel="CRM" value={openOnValue} onChange={chooseOpenOn} disabled={!shell.enabled} />,
    },
    numbers: {
      // The tiles wrap on a phone and never scroll out of sight (CRM 1c).
      wrap: true,
      read: fromHome(read, (b) => homeNumbers(b, words), "the numbers"),
      empty: {
        message: `No ${viewLabel("deals", labels).toLowerCase()} yet.`,
        hint: "Your pipeline numbers show here when the first one starts.",
        action: mode === "mirror" ? undefined : { label: newDeal, icon: "Plus", onClick: goNewDeal },
      },
    },
    places: {
      read: fromHome<HomePlace>(
        read,
        (b) =>
          placeTiles(b, words).map((t) => ({
            key: t.key,
            title: t.title,
            line: t.line,
            href: t.href,
            icon: t.icon,
            detail: t.stages ? <HomeStageBar stages={t.stages} mode={mode} /> : undefined,
          })),
        "the pipelines and lists",
      ),
      title: "Pipelines and lists",
      all: { label: "All pipelines", href: ALL_PLACES_HREF },
      empty: {
        message: empty ? "No records yet." : "Nothing to open here.",
        hint: empty
          ? "Your pipelines, leads, contacts and companies show here. Start with one deal or import a list."
          : "The pipelines and lists that you can open show here.",
        action: { label: "Open the CRM", icon: "KanbanSquare", onClick: () => pushView(`${CRM_PANE}?tab=deals`) },
      },
    },
    own: savedFunnels && body && memberScope
      ? {
          what: "the saved funnels",
          node: (
            <>
              {placesLine}
              <HomeFunnels zone={body.crm_zone} memberScope={memberScope} />
            </>
          ),
        }
      : placesLine
        ? { what: "the places", node: placesLine }
        : null,
    needs: {
      read: fromHome(read, (b) => needsRows(b, words, now), "what needs you", needsHasMore),
      all: MY_DAY_HREF,
    },
    recent: {
      read: fromHome(read, (b) => recentRows(b, words, now), "recent changes"),
      all: REPORTS_HREF,
      door: { label: "Full reports", href: REPORTS_HREF },
      empty: body ? recentEmpty(body, labels) : { message: "Nothing changed in the last 7 days." },
    },
  };

  // CRM-SET SET-2: the start panel and the Next steps sit above the Home, and
  // they draw nothing for an org off `CRM_SETUP_CHAT_ORGS`.
  return (
    <>
      <SetupStartPanel mode={mode} isAdmin={isAdmin} quiet />
      <NextStepsCards key={memberScope ?? "none"} mode={mode} isAdmin={isAdmin} labels={labels} memberScope={memberScope} />
      <AppHomeFrame {...props} />
    </>
  );
}
