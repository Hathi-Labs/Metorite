"use client";

/**
 * The sections of the app store under Installed (STORE-1, task 5573):
 * From Aroh, From your team, Built by you and Community. `AppLauncher.tsx`
 * loads this file only while the store is on and the dialog is open, so the
 * flag-off shell loads none of it.
 *
 * Reads, through the one read cache (`useCachedResource`):
 *
 *   templates        GET /api/studio/templates             (member holds `studio`)
 *   my packages      GET /api/studio/packages              (member holds `studio`)
 *   org packages     GET /api/studio/packages?scope=org    (member holds `studio`; admin only)
 *   Workshop apps    GET /api/apps                         (member holds `build.apps`)
 *
 * Writes, each through the route and the client that `/studio` uses:
 *
 *   Use as a starting point   POST /api/studio/packages/from-template (`startFromTemplate`)
 *   Customize                 POST /api/apps/{slug}/fork
 *
 * No read is wider than what the route gives this member, and no action
 * shows to a member whose right the route refuses.
 */
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { canUseFeature } from "@/lib/access";
import type { AppMeta } from "@/app/build/apps/lib/types";
import { StudioOff, listOrgPackages, listPackages, type OrgPackages, type PackageSummary } from "@/lib/studio/realDoor";
import { listTemplates, startFromTemplate, type AppTemplate } from "@/lib/studio/templatesApi";
import { useCachedResource } from "@/lib/useCachedResource";
import {
  CUSTOMIZE, STORE_WORDS, arohCards, teamCards, yourCards, type StoreCard,
} from "./appStore";
import { StoreCardBody, StoreCardFoot, storeCardFrame } from "./AppStoreCard";

/** Null means the route is off for this member: 404 or 403. */
async function readApps(): Promise<AppMeta[] | null> {
  const res = await fetch("/api/apps", { cache: "no-store" });
  if (res.status === 404 || res.status === 403) return null;
  if (!res.ok) throw new Error("apps_failed");
  const data = (await res.json().catch(() => [])) as unknown;
  return Array.isArray(data) ? (data as AppMeta[]) : [];
}

async function readPackages(): Promise<PackageSummary[] | null> {
  try {
    return await listPackages();
  } catch (e) {
    if (e instanceof StudioOff) return null;
    throw e;
  }
}

async function readOrg(): Promise<OrgPackages | null> {
  try {
    return await listOrgPackages();
  } catch (e) {
    if (e instanceof StudioOff) return null;
    throw e;
  }
}

/** A section head, as the Installed section draws it. */
export function StoreHeading({ id, children }: { id: string; children: string }) {
  return (
    <h3 id={id} className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
      {children}
    </h3>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`store-${id}`} data-store-section={id}>
      <StoreHeading id={`store-${id}`}>{title}</StoreHeading>
      {children}
    </section>
  );
}

function Note({ children }: { children: string }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}

/** Two card-sized bars, so the section keeps its height while it reads (M1). */
function Loading({ label }: { label: string }) {
  return (
    <div role="status" aria-label={`Loading ${label}`} className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
      <Skeleton className="h-[5.5rem]" />
      <Skeleton className="h-[5.5rem]" />
    </div>
  );
}

function Failed({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-destructive">
      <span>{STORE_WORDS.readFailed}</span>
      <Button variant="secondary" size="sm" onClick={onRetry}>Try again</Button>
    </div>
  );
}

function Grid({ cards, act, pending, onClose }: {
  cards: readonly StoreCard[];
  act: (card: StoreCard, what: "main" | "customize") => void;
  pending: string | null;
  onClose: () => void;
}) {
  return (
    <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {cards.map((c) => (
        <li key={c.key} data-store-card={c.key} className={storeCardFrame()}>
          <StoreCardBody icon={c.icon} name={c.name} line={c.line} />
          <StoreCardFoot publisher={c.publisher}>
            <span className="flex flex-wrap items-center justify-end gap-1">
              {c.customize && (
                <Button
                  variant="ghost"
                  size="sm"
                  loading={pending === `${c.key}:customize`}
                  disabled={pending !== null}
                  onClick={() => act(c, "customize")}
                  aria-label={`${CUSTOMIZE} ${c.name}`}
                >
                  {CUSTOMIZE}
                </Button>
              )}
              {c.action.kind === "link" && (
                <Button variant="secondary" size="sm" href={c.action.href} onClick={onClose} aria-label={`${c.action.label} ${c.name}`}>
                  {c.action.label}
                </Button>
              )}
              {c.action.kind === "template" && (
                <Button
                  variant="secondary"
                  size="sm"
                  loading={pending === `${c.key}:main`}
                  disabled={pending !== null}
                  onClick={() => act(c, "main")}
                  aria-label={`${c.action.label}: ${c.name}`}
                >
                  {c.action.label}
                </Button>
              )}
              {c.action.kind === "none" && (
                <span className="text-[11px] text-muted-foreground">{c.action.note}</span>
              )}
            </span>
          </StoreCardFoot>
        </li>
      ))}
    </ul>
  );
}

export default function AppStoreSections({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const { access } = useAccess();
  const me = (access.email ?? "").toLowerCase();
  const studio = canUseFeature(access, "studio");
  const build = canUseFeature(access, "build.apps");

  const templates = useCachedResource<AppTemplate[] | null>(studio ? "store:/api/studio/templates" : null, () => listTemplates());
  const packages = useCachedResource<PackageSummary[] | null>(studio ? "store:/api/studio/packages" : null, readPackages);
  const org = useCachedResource<OrgPackages | null>(studio ? "store:/api/studio/packages?scope=org" : null, readOrg);
  const apps = useCachedResource<AppMeta[] | null>(build ? "store:/api/apps" : null, readApps);

  const [pending, setPending] = useState<string | null>(null);
  const [actError, setActError] = useState<{ section: string; message: string } | null>(null);

  async function act(card: StoreCard, what: "main" | "customize", section: string) {
    if (pending) return;
    setPending(`${card.key}:${what}`);
    setActError(null);
    try {
      if (what === "main" && card.action.kind === "template") {
        const r = await startFromTemplate(card.action.template);
        if (r.ok) {
          onClose();
          router.push(r.href);
        } else setActError({ section, message: r.message });
      } else if (what === "customize" && card.customize) {
        // The fork route of `/studio` (AppsGallery "Duplicate"). It needs view access only.
        const res = await fetch(`/api/apps/${encodeURIComponent(card.customize)}/fork`, { method: "POST" });
        const data = (await res.json().catch(() => ({}))) as { slug?: string; detail?: unknown };
        if (res.ok && data.slug) {
          onClose();
          router.push(`/build/apps/${encodeURIComponent(data.slug)}/edit`);
        } else {
          const detail = typeof data.detail === "string" && data.detail ? data.detail : null;
          setActError({ section, message: detail ?? "The copy was not made. Try again." });
        }
      }
    } catch {
      setActError({ section, message: "The server did not answer. Try again." });
    } finally {
      setPending(null);
    }
  }

  const errorOf = (section: string) =>
    actError?.section === section ? (
      <p role="alert" className="mt-2 text-xs text-destructive">{actError.message}</p>
    ) : null;

  // ── From Aroh ────────────────────────────────────────────────────────────
  let aroh: React.ReactNode;
  if (!studio) aroh = <Note>{STORE_WORDS.arohNoStudio}</Note>;
  else if (templates.loading) aroh = <Loading label={STORE_WORDS.aroh} />;
  else if (templates.error && templates.data === undefined) aroh = <Failed onRetry={templates.refresh} />;
  else if (templates.data === null) aroh = <Note>{STORE_WORDS.arohNoStudio}</Note>;
  else {
    const cards = arohCards(templates.data ?? [], build);
    aroh = cards.length === 0 ? <Note>{STORE_WORDS.arohEmpty}</Note> : (
      <Grid cards={cards} pending={pending} onClose={onClose} act={(c, w) => void act(c, w, "aroh")} />
    );
  }

  // ── From your team ───────────────────────────────────────────────────────
  let team: React.ReactNode;
  const teamReads = [build ? apps : null, studio ? org : null].filter((r) => r !== null);
  if (teamReads.length === 0) team = <Note>{STORE_WORDS.teamNoRead}</Note>;
  else if (teamReads.some((r) => r.loading)) team = <Loading label={STORE_WORDS.team} />;
  else if (teamReads.every((r) => r.error && r.data === undefined)) {
    team = <Failed onRetry={() => teamReads.forEach((r) => r.refresh())} />;
  } else {
    const cards = teamCards(apps.data ?? null, org.data ?? null, me);
    // One read failed and another answered: draw what came, and say what did not.
    const partial = teamReads.some((r) => r.error && r.data === undefined);
    team = (
      <>
        {cards.length === 0 ? (partial ? null : <Note>{STORE_WORDS.teamEmpty}</Note>) : (
          <Grid cards={cards} pending={pending} onClose={onClose} act={(c, w) => void act(c, w, "team")} />
        )}
        {partial && <div className="mt-2"><Failed onRetry={() => teamReads.forEach((r) => r.refresh())} /></div>}
      </>
    );
  }

  // ── Built by you ─────────────────────────────────────────────────────────
  let yours: React.ReactNode;
  const yourReads = [studio ? packages : null, build ? apps : null].filter((r) => r !== null);
  if (yourReads.length === 0) yours = <Note>{STORE_WORDS.youNoRead}</Note>;
  else if (yourReads.some((r) => r.loading)) yours = <Loading label={STORE_WORDS.you} />;
  else if (yourReads.every((r) => r.error && r.data === undefined)) {
    yours = <Failed onRetry={() => yourReads.forEach((r) => r.refresh())} />;
  } else {
    const cards = yourCards(packages.data ?? null, apps.data ?? null, me);
    // One read failed and another answered: draw what came, and say what did not.
    const partial = yourReads.some((r) => r.error && r.data === undefined);
    yours = (
      <>
        {cards.length === 0 ? (partial ? null : <Note>{STORE_WORDS.youEmpty}</Note>) : (
          <Grid cards={cards} pending={pending} onClose={onClose} act={(c, w) => void act(c, w, "you")} />
        )}
        {partial && <div className="mt-2"><Failed onRetry={() => yourReads.forEach((r) => r.refresh())} /></div>}
      </>
    );
  }

  return (
    <>
      <Section id="aroh" title={STORE_WORDS.aroh}>{aroh}{errorOf("aroh")}</Section>
      <Section id="team" title={STORE_WORDS.team}>{team}{errorOf("team")}</Section>
      <Section id="you" title={STORE_WORDS.you}>{yours}{errorOf("you")}</Section>
      <Section id="community" title={STORE_WORDS.community}>
        <Note>{STORE_WORDS.communitySoon}</Note>
      </Section>
    </>
  );
}
