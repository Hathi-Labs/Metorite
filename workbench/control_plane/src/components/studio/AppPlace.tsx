"use client";

/**
 * The teams and everyone in the company, in the tab "Who can open it" (WS-STU SHARE-3a-2b, task 6862). It is dark behind
 * `NEXT_PUBLIC_STUDIO_SHARE`, as the whole tab.
 *
 * The list has one row for each place, with Update and Remove. A press gives the card of the act, in the place of the
 * lists. The card of an add and of an update holds the terms of the install (`InstallTerms`), because the reader agrees
 * to them with the second press.
 *
 * This file decides nothing. `lib/studio/appPlace.ts` holds the calls, and `lib/studio/appPlaceModel.ts` the words.
 *
 * Fence: `AppPlace.test.tsx`.
 */
import AccessRow, { TOUCH } from "@/components/studio/AccessRow";
import { InstallTerms } from "@/components/studio/InstallWords";
import ShareFacts from "@/components/studio/ShareFacts";
import Button from "@/components/ui/Button";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { type Audience, EVERYONE } from "@/lib/studio/appAccessModel";
import type { PlaceStep } from "@/lib/studio/appPlace";
import {
  type Place, type PlaceAct, PLACE_BUTTON, mayUpdate, placeDone, placeFacts, placeLabel, placeName, placeNotes, placeRowWords, placeTitle, placesOf,
} from "@/lib/studio/appPlaceModel";

const HEAD = "text-sm font-semibold text-foreground rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** What the app states of itself, for the terms. */
export interface AppWords {
  purpose?: string | null;
  labels?: Record<string, string>;
}

export function PlacePanel({ step, data, busy, problem, rolesOn, panelId, app, onPress, onAgain, onAsk, onCancel }: {
  step: PlaceStep; data: Audience; busy: boolean; problem: string | null; rolesOn: boolean | null; panelId: string; app?: AppWords;
  onPress: () => void; onAgain: () => void; onAsk: () => void; onCancel: () => void;
}) {
  const { act, to, phase, answer } = step;
  const done = placeDone(answer) && act !== "remove";
  const ready = phase === "ready";
  // The answer of the server for this app is newer than the state of the window.
  const facts = ready ? placeFacts(act, to, data, { rolesOn: step.rolesOn ?? rolesOn, ways: step.ways, core: step.core, answer }) : [];
  return (
    <section aria-labelledby={panelId} aria-busy={phase === "checking" || busy || undefined} data-step={`place-${phase}`}
      className="flex flex-col gap-3 rounded-lg border border-border bg-secondary/40 p-3">
      <h3 id={panelId} tabIndex={-1} className={`break-words ${HEAD}`}>{placeTitle(act, to)}</h3>
      {phase === "checking" ? <SkeletonRows count={3} label="Reading what this changes" /> : null}
      {step.words ? <p role="alert" className={`break-words text-sm ${phase === "ready" || phase === "again" ? "text-destructive" : "text-foreground"}`}>{step.words}</p> : null}
      {problem ? <p role="alert" className="break-words text-sm text-destructive">{problem}</p> : null}
      {ready ? <ShareFacts facts={facts} notes={placeNotes(act, to, answer)} /> : null}
      {ready && answer && !done ? (
        <div className="flex flex-col gap-3 border-t border-border pt-3" data-place-terms>
          <InstallTerms answer={answer} purpose={app?.purpose} labels={app?.labels} />
        </div>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="secondary" size="sm" className={TOUCH} disabled={busy} onClick={onCancel}>
          {done || phase === "refused" || phase === "waits" ? "Back" : "Cancel"}
        </Button>
        {phase === "again" ? <Button type="button" variant="primary" size="sm" className={TOUCH} loading={busy} onClick={onAgain}>Try again</Button> : null}
        {phase === "refused" && step.offer ? <Button type="button" variant="primary" size="sm" className={TOUCH} loading={busy} onClick={onAsk}>Ask for approval</Button> : null}
        {ready && !done ? (
          <Button type="button" variant={act === "remove" ? "destructive" : "primary"} size="sm" className={TOUCH} loading={busy} onClick={onPress}>{PLACE_BUTTON[act]}</Button>
        ) : null}
      </div>
    </section>
  );
}

/** The list of the places, with the field that adds one. With no `acts`, the list is a list of facts. */
export function Places({ data, ids, mayAct, acts, search, onPlace }: {
  data: Audience; ids: { places: string; place: string; row: (scope: string) => string; update: (scope: string) => string };
  /** The reader may share in this window, and an act may start now. */
  mayAct: boolean; acts: boolean;
  search: (query: string) => Promise<SearchHit[]>; onPlace: (act: PlaceAct, to: Place) => void;
}) {
  const rows = placesOf(data);
  // An app with no version goes nowhere. The section of the people says it one time.
  const adds = mayAct && data.liveVersion !== null;
  if (rows.length === 0 && !adds) return null;
  return (
    <section aria-labelledby={ids.places} className="flex flex-col gap-3">
      <h3 id={ids.places} tabIndex={-1} className={HEAD}>Teams and everyone</h3>
      {adds ? (
        <div className="flex flex-col gap-1">
          <label htmlFor={ids.place} className="text-xs text-muted-foreground">Share with a team or with everyone in the company</label>
          <SearchPicker id={ids.place} label="Teams and everyone" placeholder="Search a team" search={search} searchKey={rows.map((i) => i.scope).join(",")}
            searchEmpty openOnFocus={false} value={null} disabled={!acts} className={TOUCH}
            errorText={() => "The search did not work. Type again to try once more."}
            onChange={(hit) => { if (hit) onPlace("add", { scope: hit.id, name: hit.id === EVERYONE ? null : hit.name }); }} />
        </div>
      ) : null}
      {rows.length > 0 ? (
        <ul aria-label="Teams and everyone who have the app" className="divide-y divide-border rounded-lg border border-border">
          {rows.map((i) => {
            const to = { scope: i.scope, name: i.name };
            const about = placeRowWords(i, data.liveVersion);
            return (
              <AccessRow key={i.scope} subject={i.scope} icon={i.kind === "org" ? "Building2" : "Users"} name={placeLabel(to)} detail={null}
                action={mayAct ? (
                  <span className="flex items-center gap-1">
                    {mayUpdate(i) ? (
                      <Button id={ids.update(i.scope)} type="button" variant="secondary" size="sm" className={TOUCH} disabled={!acts}
                        aria-label={`Update the app for ${placeName(to)}`} onClick={() => onPlace("update", to)}>Update</Button>
                    ) : null}
                    <Button id={ids.row(i.scope)} type="button" variant="ghost" size="sm" className={TOUCH} disabled={!acts}
                      aria-label={`Remove the app from ${placeName(to)}`} onClick={() => onPlace("remove", to)}>Remove</Button>
                  </span>
                ) : undefined}>
                {about ? <span className="block break-words text-xs text-muted-foreground">{about}</span> : null}
              </AccessRow>
            );
          })}
        </ul>
      ) : null}
      {data.installsMore > 0 ? <p className="text-xs text-muted-foreground">{data.installsMore} more {data.installsMore === 1 ? "team has" : "teams have"} the app and {data.installsMore === 1 ? "does" : "do"} not show here.</p> : null}
    </section>
  );
}
