"use client";

/**
 * /open: the page behind the link of a WhatsApp message (WN-4,
 * `proactive_reach.md` §9.4).
 *
 * `/open?item=<key>&org=<organization id>`. A signed-out member goes to the
 * sign-in first, and `proxy.ts` brings them back here with the same query.
 * `OrgLinkGate` then picks the account of the organization and removes `org`.
 * Only after that does this page ask the server. A member who chose "Stay here"
 * asks as the account that they kept, and the server finds no item. The page
 * then replaces itself with the item, so Back does not return here.
 *
 * WhatsApp fetches a link for its preview. The page acts from the browser
 * only, so that fetch opens nothing.
 */
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";

import { markNudgeTab, rememberNudgeVisit, storageOf } from "@/lib/shell/installPrompt";

import { openItem, readLink } from "./lib/openItem";

/** The account can fail to load. After this time the page offers a retry. */
const STUCK_MS = 20_000;

/** One visit for each load of the page, also when React runs an effect twice. */
let counted = false;

function countVisit() {
  if (counted) return;
  counted = true;
  rememberNudgeVisit(storageOf("localStorage"));
}

type View = "opening" | "gone" | "retry";

function Shown({ view }: { view: View }) {
  const router = useRouter();
  const home = { label: "Open My Day", onClick: () => router.replace("/") };
  return (
    <div className="flex h-full flex-col">
      <AppTopBar icon="ExternalLink" title="Open item" />
      <div className="flex flex-1 flex-col" aria-live="polite">
        {view === "opening" && <EmptyState icon="Hourglass" message="Opening the item." />}
        {view === "gone" && (
          <EmptyState
            icon="CircleCheck"
            message="This item is closed, or you cannot open it any more."
            hint="My Day shows what still needs you."
            action={home}
          />
        )}
        {view === "retry" && (
          <EmptyState
            icon="RefreshCw"
            message="The item did not open."
            hint="Check your connection and try again."
            action={{ label: "Try again", onClick: () => window.location.reload() }}
          />
        )}
      </div>
    </div>
  );
}

function OpenItem() {
  const params = useSearchParams();
  const router = useRouter();
  const link = readLink(params ?? new URLSearchParams());
  const item = link.kind === "item" ? link.item : null;
  const [view, setView] = useState<View>("opening");

  useEffect(() => markNudgeTab(storageOf("sessionStorage")), []);

  useEffect(() => {
    if (item === null) return;
    let alive = true;
    void openItem(item).then((got) => {
      if (!alive) return;
      if (got.kind !== "retry") countVisit();
      if (got.kind === "go") router.replace(got.href);
      else setView(got.kind);
    });
    return () => {
      alive = false;
    };
  }, [item, router]);

  const waits = link.kind === "wait";
  useEffect(() => {
    if (!waits) return;
    const timer = setTimeout(() => setView("retry"), STUCK_MS);
    return () => clearTimeout(timer);
  }, [waits]);

  return <Shown view={link.kind === "bad" ? "gone" : view} />;
}

export default function OpenPage() {
  return (
    <Suspense fallback={<Shown view="opening" />}>
      <OpenItem />
    </Suspense>
  );
}
