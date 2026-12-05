"use client";

/**
 * /crm/home — the CRM Home (AH-5, task 5136, `navigation_shell.md` §4.6.9a,
 * D253).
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
 *
 * The gate (§4.6.6). The page draws only while `APP_HOME_ORGS` holds the org,
 * as the shell read says (`useAppHomeOn`). With the flag off, it reads
 * nothing and sends the member to `/crm`, so nothing a member sees changes.
 * A 404 `app_home_off` of the read sends the member to `/crm` too.
 *
 * "Open on" (§4.6.5) sits in the header, for the pane `/crm`.
 *
 * crm-router-allowed: the Home is a route of its own, and each move from it
 * opens `/crm`, another route. `pushView` changes the address only, so it
 * would leave the Home on screen (`lib/history.ts`).
 */
import { useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useSession } from "next-auth/react";

import { useAccess } from "@/components/AccessProvider";
import { AppHomeFrame, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { OpenOnControl } from "@/components/appHome/OpenOnControl";
import { homeGate, regionError, type HomePlace, type RegionRead } from "@/components/appHome/model";
import { AppTopBar } from "@/components/AppTopBar";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import type { OpenOnChoice } from "@/lib/nav";
import { chatScope } from "@/lib/sessions";
import { openOnOf, saveOpenOn, useAppHomeOn, useShellPrefs } from "@/lib/shell/shellPrefs";
import { useCachedResource } from "@/lib/useCachedResource";

import { HomeStageBar } from "../components/HomeStageBar";
import type { CrmMode } from "../lib/connect";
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
  recentEmpty,
  recentRows,
  type CrmHomeBody,
  type HomeRead,
  type HomeWords,
} from "../lib/crmHome";
import { useCompactMoney } from "../lib/useCompactMoney";
import { useSourceLabels } from "../lib/useCrmMode";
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

function CrmHome() {
  const router = useRouter();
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
  const memberScope = chatScope(access.email, access.organization?.id);
  const home = useCachedResource<HomeRead>(on ? crmHomeKey(memberScope) : null, () => fetchCrmHome());
  const labels = useSourceLabels(on);
  const money = useCompactMoney();
  // One "now" for each mount, so a relative time does not move on a render.
  const [now] = useState(() => Date.now());

  // With the flag off, the Home is not there: the CRM opens as before. The
  // read says so too, when the flag left the org after the shell read.
  const off = gate === "off" || isHomeOff(home.data);
  useEffect(() => {
    if (off) router.replace(CRM_PANE);
  }, [off, router]);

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
    const label = off ? "Opening the CRM" : "Loading the CRM Home";
    return (
      <div className="p-3 sm:p-4" role="status" aria-label={label}>
        <SkeletonRows count={3} label={label} />
      </div>
    );
  }

  const body = home.data && !isHomeOff(home.data) ? home.data : undefined;
  const read = { body, loading: home.loading, error: home.error, refresh: home.refresh };
  const words: HomeWords = { money, labels };
  const mode: CrmMode = body?.mode === "mirror" ? "mirror" : body?.mode === "native" ? "native" : null;
  const newDeal = newDealLabel(labels);
  const goNewDeal = () => router.push(NEW_DEAL_HREF);
  const empty = body ? isEmptyCrm(body) : false;

  const props: AppHomeFrameProps = {
    header: {
      title: "CRM",
      sentence: body ? homeSentence(body, words) : undefined,
      loading: home.loading,
      error: home.error,
      // In Mirror mode a record is made in Zoho, so the CRM offers no New.
      job: mode === "mirror" ? undefined : { label: newDeal, icon: "Plus", onClick: goNewDeal },
      aside: <OpenOnControl appLabel="CRM" value={openOnValue} onChange={chooseOpenOn} disabled={!shell.enabled} />,
    },
    numbers: {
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
        action: { label: "Open the CRM", icon: "KanbanSquare", onClick: () => router.push(`${CRM_PANE}?tab=deals`) },
      },
    },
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

  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-4">
      <AppHomeFrame {...props} />
    </div>
  );
}

export default function CrmHomePage() {
  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="CRM" subtitle="Home" />
      <Suspense fallback={null}>
        <CrmHome />
      </Suspense>
    </div>
  );
}
