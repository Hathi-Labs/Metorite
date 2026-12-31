"use client";

/**
 * The head of the refreshed My Day (AROH-8 stage 8b, Metorite task 4947).
 * `MyDayPage` draws it only when `MY_DAY_REFRESH` is true (`designRefresh.ts`,
 * task 7137). With the flags off, the page keeps its `PageHeader` and summary
 * line.
 *
 * One rounded band holds the greeting and the date on the card surface, and
 * a calm brand picture on the right that fades into the card (`homePictures`). The picture is
 * decoration, so `alt` is empty, and the text never sits on it. Under the
 * band, three tiles each give one number and one act (`summaryTiles`).
 *
 * The greeting is still a `PageHeader`, so the page keeps its one heading
 * shape (`pageHeading.test.ts`). The CSS of the `rf-hero` section in
 * `globals.css` makes it larger.
 */
import Image from "next/image";
import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import PageHeader from "@/components/PageHeader";
import Button from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { homePictures } from "@/components/onboarding/OnboardingFrame";
import { brand } from "@/lib/brand";

import type { SummaryTile } from "./refreshHome";

export default function RefreshHero({
  title,
  date,
  summary,
  tiles,
}: {
  /** The greeting, or `null` before the client clock exists. */
  title: string | null;
  date: string | null;
  /** The summary line of the page, or `null` when it says nothing. */
  summary: ReactNode;
  tiles: readonly SummaryTile[];
}) {
  const pictures = homePictures(brand().key);
  return (
    <div className="rf-home-head">
      <div className="rf-hero" data-testid="my-day-hero">
        <div className="rf-hero-text">
          {title ? (
            <PageHeader title={title} subtitle={date ?? undefined} className="rf-hero-head" wrapTitle />
          ) : (
            <div aria-hidden>
              <Skeleton className="h-8 w-64 max-w-full" />
              <Skeleton className="mt-2 h-4 w-40" />
            </div>
          )}
          {summary}
        </div>
        <div className="rf-hero-picture" aria-hidden="true">
          {pictures.light === pictures.dark ? (
            <Image src={pictures.light} alt="" fill sizes="(min-width: 768px) 40vw, 100vw" className="object-cover object-[50%_80%]" />
          ) : (
            <>
              <Image src={pictures.light} alt="" fill sizes="(min-width: 768px) 40vw, 100vw" className="rf-pic-light object-cover object-[50%_70%]" />
              <Image src={pictures.dark} alt="" fill sizes="(min-width: 768px) 40vw, 100vw" className="rf-pic-dark object-cover object-[50%_70%]" />
            </>
          )}
        </div>
      </div>
      {tiles.length > 0 ? (
        <ul className="rf-tiles" data-testid="my-day-tiles">
          {tiles.map((t) => (
            <li key={t.id} className="rf-tile-card" data-tile={t.id} data-empty={t.count === 0 ? "" : undefined}>
              <span className="rf-tile-icon" aria-hidden="true">
                <Icon name={t.icon} size={20} />
              </span>
              <span className="rf-tile-label">{t.label}</span>
              {t.count === null ? (
                <Skeleton className="rf-tile-count h-8 w-12" />
              ) : (
                <span className="rf-tile-count tabular-nums">{t.count}</span>
              )}
              {t.count === 0 ? <span className="rf-tile-note">{t.empty.line}</span> : null}
              <Button href={(t.count === 0 ? t.empty.act : t.act).href} variant="text" size="none" className="rf-tile-act">
                {(t.count === 0 ? t.empty.act : t.act).label}
                <Icon name="ArrowRight" size={14} />
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
