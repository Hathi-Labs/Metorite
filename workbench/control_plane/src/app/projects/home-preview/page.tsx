"use client";

/**
 * /projects/home-preview — the App Home frame on fixture data (AH-1, task
 * 5128, `navigation_shell.md` §4.6). Dark behind
 * `NEXT_PUBLIC_APP_HOME_PREVIEW`, off by default.
 *
 * It draws the frame of `components/appHome/` with constant data from this
 * file. It reads nothing and stores nothing: "Open on" here is page state,
 * and the main job shows a toast. AH-3 builds the real Projects Home at
 * `/projects/home` on the reads of AH-2.
 *
 * `?state=` picks the states of the regions, so a capture can open each one:
 *
 * - none, or `mixed`: numbers and places ready, Needs you clear, Recent failed.
 * - `ready`: every region ready, with more rows than each limit.
 * - `loading`: every region loads.
 * - `empty`: every region is empty, as for a new organization.
 *
 * It is no pane, so `nav.ts` does not list it, and the access gate of
 * `/projects` covers it (`page.test.ts` holds both).
 */
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AppHomeFrame, type AppHomeFrameProps } from "@/components/appHome/AppHomeFrame";
import { OpenOnControl } from "@/components/appHome/OpenOnControl";
import type { HomeNumber, HomePlace, HomeRow, RegionRead } from "@/components/appHome/model";
import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import ProgressBar from "@/components/ui/ProgressBar";
import { useToast } from "@/components/ui/Toast";
import type { OpenOnChoice } from "@/lib/nav";

/** AH-1: the preview draws only with the flag at 1. Off, the page says so and draws nothing. */
const HOME_PREVIEW = process.env.NEXT_PUBLIC_APP_HOME_PREVIEW === "1";

const NUMBERS: HomeNumber[] = [
  { key: "active", label: "Active projects", value: 12, icon: "FolderKanban", href: "/projects" },
  { key: "attention", label: "Need attention", value: 3, icon: "AlertTriangle", href: "/projects" },
  { key: "overdue", label: "Overdue tasks", value: 17, icon: "Clock", href: "/tasks" },
  { key: "week", label: "Due this week", value: 42, icon: "CalendarDays", href: "/tasks" },
  { key: "extra", label: "A fifth number", value: 5, href: "/projects" },
];

const SPACE_NAMES = [
  "Engineering", "Sales", "Operations", "Marketing", "Finance", "People",
  "Support", "Design", "Research", "Legal", "Facilities", "Partners",
  "Quality", "A space with a long name that does not fit on one line",
];

/** A fixed line and share for each space, so each capture draws the same page. */
const SPACES: HomePlace[] = SPACE_NAMES.map((name, i) => {
  const done = [64, 30, 85, 12, 50, 71, 40, 93, 22, 58, 5, 77, 36, 48][i];
  return {
    key: `space-${i}`,
    title: name,
    icon: "Layers",
    line: `${[8, 5, 3, 6, 2, 4, 7, 1, 3, 2, 1, 4, 2, 3][i]} projects · ${[2, 0, 1, 4, 0, 0, 3, 0, 1, 0, 0, 2, 0, 1][i]} overdue`,
    href: "/projects",
    detail: <ProgressBar percent={done} label={`${name}: share done`} size="sm" />,
  };
});

const NEEDS: HomeRow[] = [
  { key: "n1", title: "Send the quote to Acme", meta: "Overdue 2 days", icon: "AlertCircle", href: "/tasks" },
  { key: "n2", title: "Review the launch plan", meta: "Due today", icon: "Clock", href: "/tasks" },
  { key: "n3", title: "Approve the March budget", meta: "Due today", icon: "Clock", href: "/tasks" },
  { key: "n4", title: "Ana mentioned you on Website refresh", meta: "1 h ago", icon: "AtSign", href: "/tasks" },
  { key: "n5", title: "Fix the sign-in bug", meta: "Due today", icon: "Clock", href: "/tasks" },
  { key: "n6", title: "Plan the team offsite", meta: "Due today", icon: "Clock", href: "/tasks" },
];

const RECENT: HomeRow[] = [
  { key: "r1", title: "Website refresh: on track", meta: "Update by Ana", icon: "MessageSquare", href: "/projects" },
  { key: "r2", title: "Mobile app 2.0 is complete", meta: "Yesterday", icon: "CheckCircle2", href: "/projects" },
  { key: "r3", title: "Data migration: at risk", meta: "Update by Ben", icon: "MessageSquare", href: "/projects" },
  { key: "r4", title: "Hiring plan: off track", meta: "Update by Chen", icon: "MessageSquare", href: "/projects" },
  { key: "r5", title: "Q3 report is complete", meta: "3 days ago", icon: "CheckCircle2", href: "/projects" },
  { key: "r6", title: "Support portal: on track", meta: "Update by Dev", icon: "MessageSquare", href: "/projects" },
  { key: "r7", title: "Brand refresh is complete", meta: "Last week", icon: "CheckCircle2", href: "/projects" },
];

type PreviewState = "mixed" | "ready" | "loading" | "empty";

const ready = <T,>(data: T[]): RegionRead<T> => ({ data, loading: false, error: null });
const LOADING: RegionRead<never> = { loading: true, error: null };
const FAILED: RegionRead<never> = { loading: false, error: "Could not load recent changes. Try again." };

function readsFor(state: PreviewState) {
  if (state === "loading") return { numbers: LOADING, places: LOADING, needs: LOADING, recent: LOADING };
  if (state === "empty") return { numbers: ready<HomeNumber>([]), places: ready<HomePlace>([]), needs: ready<HomeRow>([]), recent: ready<HomeRow>([]) };
  if (state === "ready") return { numbers: ready(NUMBERS), places: ready(SPACES), needs: ready(NEEDS), recent: ready(RECENT) };
  return { numbers: ready(NUMBERS), places: ready(SPACES), needs: ready<HomeRow>([]), recent: FAILED };
}

function Preview() {
  const params = useSearchParams();
  const raw = params.get("state");
  const state: PreviewState = raw === "ready" || raw === "loading" || raw === "empty" ? raw : "mixed";
  const [openOn, setOpenOn] = useState<OpenOnChoice>("home");
  const toast = useToast();
  const reads = readsFor(state);
  const sentence =
    state === "loading" ? undefined : state === "empty" ? "No projects yet." : "12 active projects. 3 need attention.";
  const props: AppHomeFrameProps = {
    header: {
      title: "Projects",
      sentence,
      loading: state === "loading",
      job: { label: "New project", onClick: () => toast.show({ key: "home-preview", title: "The preview saves nothing." }) },
      aside: <OpenOnControl appLabel="Projects" value={openOn} onChange={setOpenOn} />,
    },
    numbers: {
      read: reads.numbers,
      empty: { message: "No numbers yet.", hint: "Your numbers show here when the first project starts." },
    },
    places: {
      read: reads.places,
      title: "Spaces",
      all: { label: "All spaces", href: "/projects" },
      empty: {
        message: "No spaces yet.",
        hint: "A space holds the projects of one team.",
        action: { label: "New space", icon: "Plus", onClick: () => toast.show({ key: "home-preview", title: "The preview saves nothing." }) },
      },
    },
    needs: { read: reads.needs, all: "/tasks" },
    recent: {
      read: reads.recent,
      all: "/projects",
      empty: { message: "Nothing changed lately.", hint: "Project updates and finished projects show here." },
    },
  };
  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-4">
      <AppHomeFrame {...props} />
    </div>
  );
}

export default function HomePreviewPage() {
  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="Projects" subtitle="Home preview" />
      {HOME_PREVIEW ? (
        <Suspense fallback={null}>
          <Preview />
        </Suspense>
      ) : (
        <div className="p-3 sm:p-4">
          <EmptyState icon="LayoutDashboard" message="The Home preview is off." hint="A developer turns it on for this deployment." />
        </div>
      )}
    </div>
  );
}
