"use client";

/**
 * /projects/home — the Projects Home (AH-3, task 5130, `navigation_shell.md`
 * §4.6.7, D253).
 *
 * The App Home frame (`components/appHome/`) on real reads. One page to see
 * every space, the projects that need attention and the member's own work,
 * and to choose where to go next.
 *
 * The reads (§4.6.3 rule 4, each through `useCachedResource`):
 *
 * - `GET /projects/summary` (AH-2) feeds the header, the numbers, the places,
 *   Need attention and Recent. `lib/projectsHome.ts` maps it, and the page
 *   computes nothing.
 * - Needs me reads the shell's needs feed (`lib/shell/needs.ts`), the one
 *   read that My Day and the bell share: my overdue and due-today tasks, and
 *   my unread notifications. Home reads no notification list of its own.
 *
 * The gate (§4.6.6). The page draws only while `APP_HOME_ORGS` holds the org,
 * as the shell read says (`useAppHomeOn`). With the flag off, it reads
 * nothing and sends the member to `/projects`, so nothing a member sees
 * changes. The route keeps the access gate of `/projects` (`page.test.ts`).
 *
 * "Open on" (§4.6.5) sits in the header. It reads `openOnOf` and saves
 * `saveOpenOn`, for the pane `/projects`.
 */
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useSession } from "next-auth/react";

import { useAccess } from "@/components/AccessProvider";
import { AppHomeFrame, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { OpenOnControl } from "@/components/appHome/OpenOnControl";
import type { HomePlace, HomeRow, RegionRead } from "@/components/appHome/model";
import { regionError } from "@/components/appHome/model";
import { AppTopBar } from "@/components/AppTopBar";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import type { OpenOnChoice } from "@/lib/nav";
import { fetchNeeds, needsKey, type NeedsFeed } from "@/lib/shell/needs";
import { openOnOf, saveOpenOn, useAppHomeOn, useShellPrefs } from "@/lib/shell/shellPrefs";
import { useCachedResource } from "@/lib/useCachedResource";

import { MixBar } from "../components/NodeDashboard";
import { projectsApi, projectsKey, type NodeSummary } from "../lib/api";
import {
  ATTENTION_ALL,
  ATTENTION_ALL_HREF,
  ATTENTION_LIMIT,
  MY_TASKS_HREF,
  NEW_PROJECT_HREF,
  REPORTS_HREF,
  attentionRows,
  homeGate,
  homeNumbers,
  homeSentence,
  needsHasMore,
  needsRows,
  recentRows,
  spaceTiles,
} from "../lib/projectsHome";
import { spaceMarker } from "../lib/tree";

/** The pane whose "Open on" this page sets. */
const PANE = "/projects";

/** A region read from one summary read, with the rows that it maps to. */
function fromSummary<T>(
  read: { data: NodeSummary | undefined; loading: boolean; error: string | null; refresh: () => void },
  map: (s: NodeSummary) => T[],
  what: string,
): RegionRead<T> {
  return {
    data: read.data ? map(read.data) : undefined,
    loading: read.loading,
    error: read.error ? regionError(what) : null,
    refresh: read.refresh,
  };
}

function ProjectsHome() {
  const router = useRouter();
  const params = useSearchParams();
  const toast = useToast();
  const shell = useShellPrefs();
  const appHome = useAppHomeOn();
  const { loading: accessLoading } = useAccess();
  const { status } = useSession();
  const gate = homeGate({
    enabled: shell.enabled,
    answered: shell.answered,
    appHome,
    settling: accessLoading || status === "loading",
  });

  // With the flag off, the Home is not there: Projects opens as before.
  useEffect(() => {
    if (gate === "off") router.replace(PANE);
  }, [gate, router]);

  const on = gate === "on";
  const summary = useCachedResource<NodeSummary>(on ? projectsKey("summary") : null, () => projectsApi.portfolio());
  const needs = useCachedResource<NeedsFeed>(on ? needsKey() : null, () => fetchNeeds());
  // One "now" for each mount, so a relative time does not move on a render.
  const [now] = useState(() => Date.now());

  const [openOn, setOpenOn] = useState<OpenOnChoice | null>(null);
  const openOnValue = openOn ?? openOnOf(shell.stored, PANE);
  const chooseOpenOn = (next: OpenOnChoice) => {
    setOpenOn(next);
    saveOpenOn(PANE, next).catch(() => {
      setOpenOn(null);
      toast.show({
        key: "projects-open-on",
        variant: "error",
        title: "Could not save where Projects opens.",
        description: "Nothing changed. Try again.",
      });
    });
  };

  if (!on) {
    return (
      <div className="p-3 sm:p-4" role="status" aria-label={gate === "off" ? "Opening Projects" : "Loading the Projects Home"}>
        <SkeletonRows count={3} label={gate === "off" ? "Opening Projects" : "Loading the Projects Home"} />
      </div>
    );
  }

  const showAllAttention = params.get("attention") === ATTENTION_ALL;
  const attention = fromSummary<HomeRow>(summary, attentionRows, "the projects that need attention");
  const needsShown = needs.data ? needsRows(needs.data, now) : undefined;
  const needsRead: RegionRead<HomeRow> = {
    data: needsShown,
    loading: needs.loading,
    error: needs.error ? regionError("what needs you") : null,
    hasMore: needs.data && needsShown ? needsHasMore(needs.data, needsShown.length) : false,
    refresh: needs.refresh,
  };

  const props: AppHomeFrameProps = {
    header: {
      title: "Projects",
      sentence: summary.data ? homeSentence(summary.data) : undefined,
      loading: summary.loading,
      error: summary.error,
      job: { label: "New project", icon: "Plus", onClick: () => router.push(NEW_PROJECT_HREF) },
      aside: <OpenOnControl appLabel="Projects" value={openOnValue} onChange={chooseOpenOn} disabled={!shell.enabled} />,
    },
    numbers: {
      read: fromSummary(summary, homeNumbers, "the numbers"),
      empty: {
        message: "No projects yet.",
        hint: "Your numbers show here when the first project starts.",
        action: { label: "New project", icon: "Plus", onClick: () => router.push(NEW_PROJECT_HREF) },
      },
    },
    places: {
      read: fromSummary<HomePlace>(
        summary,
        (s) =>
          spaceTiles(s).map((t) => ({
            key: t.key,
            title: t.title,
            line: t.line,
            href: t.href,
            icon: spaceMarker(t.child).icon,
            detail: <MixBar counts={t.child.by_category} total={t.child.tasks} />,
          })),
        "the spaces",
      ),
      title: "Spaces",
      all: { label: "All spaces", href: REPORTS_HREF },
      empty: {
        message: "No spaces yet.",
        hint: "A space holds the projects of one team. Make one in Projects.",
        action: { label: "Open Projects", icon: "FolderKanban", onClick: () => router.push(PANE) },
      },
    },
    list: {
      title: "Need attention",
      read: attention,
      limit: showAllAttention ? Math.max(ATTENTION_LIMIT, attention.data?.length ?? 0) : ATTENTION_LIMIT,
      all: ATTENTION_ALL_HREF,
      empty: {
        message: "No project needs attention.",
        hint: "A project shows here when it has overdue tasks, or its latest update says at risk or off track.",
      },
      tone: "success",
    },
    needs: { read: needsRead, all: MY_TASKS_HREF },
    recent: {
      read: fromSummary(summary, (s) => recentRows(s, now), "recent changes"),
      all: REPORTS_HREF,
      empty: { message: "Nothing changed lately.", hint: "Project updates and completed projects show here." },
    },
  };

  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-4">
      <AppHomeFrame {...props} />
    </div>
  );
}

export default function ProjectsHomePage() {
  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="Projects" subtitle="Home" />
      <Suspense fallback={null}>
        <ProjectsHome />
      </Suspense>
    </div>
  );
}
