"use client";

/**
 * The tab "Who can open it" of the window "Who can use this app" (WS-STU SHARE-3a-2a, task 6861). It is dark behind
 * `NEXT_PUBLIC_STUDIO_SHARE` (`lib/studio/shareFlag.ts`).
 *
 * The reader picks a person, reads a card and presses Share. A press on Remove gives a card too. So each act has two
 * presses, and the card takes the place of the field and the list. One thing is on the screen at a time, also on a phone.
 *
 * The teams and everyone in the company have a list and a card of their own (`AppPlace.tsx`, SHARE-3a-2b).
 *
 * This file decides nothing. `lib/studio/appShare.ts` holds the calls and the rules of an act, and
 * `lib/studio/appShareModel.ts` holds the words.
 *
 * Fence: `AppShare.test.tsx`.
 */
import { useEffect, useId, useRef } from "react";

import AccessRow, { TOUCH } from "@/components/studio/AccessRow";
import { type AppWords, PlacePanel, Places } from "@/components/studio/AppPlace";
import ShareFacts from "@/components/studio/ShareFacts";
import Button from "@/components/ui/Button";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { REFUSED_SHARE_WORDS, SIGNED_OUT_WORDS } from "@/lib/studio/appAccess";
import { shown, subjectName } from "@/lib/studio/appAccessModel";
import type { Place, PlaceAct } from "@/lib/studio/appPlaceModel";
import type { ShareView, Step, Who } from "@/lib/studio/appShare";
import {
  type Act, type Block, LIST_FAILED_WORDS, LIST_OLD_WORDS, NOT_THERE_WORDS, UNSURE_FIX_WORDS, blockOf, cardFacts, cardNotes, cardTitle, personName, personWords, sharedAlready,
} from "@/lib/studio/appShareModel";

type Offer = "keep" | "restore" | "approval";

export interface ShareTabProps {
  view: ShareView;
  /** The session says that the reader may share. The server checks each act again. */
  mayShare: boolean;
  /** The roles are on. Null while that is not known. */
  rolesOn: boolean | null;
  search: (query: string) => Promise<SearchHit[]>;
  /** The teams and everyone, for the second field. */
  searchPlaces: (query: string) => Promise<SearchHit[]>;
  /** What the app states of itself, for the terms of a team. */
  app?: AppWords;
  onStart: (act: Act, who: Who) => void;
  onPlace: (act: PlaceAct, to: Place) => void;
  onPress: () => void;
  onAgain: () => void;
  onFix: (offer: Offer) => void;
  onCancel: () => void;
  /** Read a page: the cursor, or null for the first one. */
  onPage: (after: string | null) => void;
  onReadAgain: () => void;
}

const OFFERS: Readonly<Record<Offer, string>> = { keep: "Keep", restore: "Restore", approval: "Ask for approval" };

/** The words of the button of an offer. When nobody knows if the last press worked, it is the same press again. */
const offerWords = (offer: Offer, view: ShareView): string => (view.problem === UNSURE_FIX_WORDS ? "Try again" : OFFERS[offer]);

/** The words of a step with no card, and the one button that helps. */
function Asked({ words, problem, button }: { words: string; problem: string | null; button: React.ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2">
      <p className="break-words text-sm text-foreground">{words}</p>
      {problem ? <p role="alert" className="break-words text-sm text-destructive">{problem}</p> : null}
      {button}
    </div>
  );
}

/** The facts of one act, in the place of the field and the list. */
function Panel({ step, view, rolesOn, panelId, onPress, onAgain, onFix, onCancel }: {
  step: Exclude<Step, { kind: "pick" | "stopped" | "place" }>; panelId: string;
} & Pick<ShareTabProps, "view" | "rolesOn" | "onPress" | "onAgain" | "onFix" | "onCancel">) {
  const card = step.kind === "card" ? step.card : null;
  const person = card?.person ?? { name: step.who.name, email: step.who.email };
  const name = personName(person);
  const nothing = card !== null && sharedAlready(card);
  return (
    <section aria-labelledby={panelId} aria-busy={step.kind === "checking" || view.busy || undefined} data-step={step.kind}
      className="flex flex-col gap-3 rounded-lg border border-border bg-secondary/40 p-3">
      <div>
        <h3 id={panelId} tabIndex={-1} className="break-words text-sm font-semibold text-foreground rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{cardTitle(step.act, name)}</h3>
        {name === shown(person.email) ? null : <p className="break-all text-xs text-muted-foreground">{shown(person.email)}</p>}
      </div>
      {step.kind === "checking" ? <SkeletonRows count={2} label="Reading what this changes" /> : null}
      {step.kind === "card" && step.lead ? <p role="alert" className="break-words text-sm text-destructive">{step.lead}</p> : null}
      {step.kind === "again" ? <p role="alert" className="break-words text-sm text-destructive">{step.words}</p> : null}
      {step.kind === "refused" ? (
        <Asked words={step.words} problem={view.problem} button={null} />
      ) : null}
      {card ? <ShareFacts facts={cardFacts(card, rolesOn)} notes={cardNotes(card)} /> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="secondary" size="sm" className={TOUCH} disabled={view.busy} onClick={onCancel}>
          {nothing || step.kind === "refused" ? "Back" : "Cancel"}
        </Button>
        {step.kind === "again" ? (
          <Button type="button" variant="primary" size="sm" className={TOUCH} loading={view.busy} onClick={onAgain}>{step.settle ? "Check again" : "Try again"}</Button>
        ) : null}
        {step.kind === "refused" && step.offer ? (
          <Button type="button" variant="primary" size="sm" className={TOUCH} loading={view.busy} onClick={() => onFix(step.offer as Offer)}>{offerWords(step.offer, view)}</Button>
        ) : null}
        {card && !nothing ? (
          <Button type="button" variant={step.act === "share" ? "primary" : "destructive"} size="sm" className={TOUCH} loading={view.busy} onClick={onPress}>
            {step.act === "share" ? "Share" : "Remove"}
          </Button>
        ) : null}
      </div>
    </section>
  );
}

/** The ids of the parts that take the focus. */
export const shareIds = (prefix: string) => ({ panel: `${prefix}-panel`, field: `${prefix}-field`, people: `${prefix}-people`, fix: `${prefix}-fix`, remove: (user: string) => `${prefix}-remove-${user}`,
  places: `${prefix}-places`, place: `${prefix}-place`, row: (scope: string) => `${prefix}-row-${scope}`, update: (scope: string) => `${prefix}-update-${scope}` });

/** The tab, from one state. It holds no call, so a test draws each state. */
export function ShareTab(p: ShareTabProps & { ids: ReturnType<typeof shareIds> }) {
  const { view, ids } = p;
  const { found, step } = view;
  if (!found) return <SkeletonRows count={4} label="Loading who can use this app" />;
  if (found.kind !== "ok") {
    const words = found.kind === "signedOut" ? SIGNED_OUT_WORDS : found.kind === "refused" ? REFUSED_SHARE_WORDS
      : found.kind === "off" || found.kind === "gone" ? NOT_THERE_WORDS : LIST_FAILED_WORDS;
    return (
      <div className="flex flex-col items-start gap-2">
        <p role="alert" className="break-words text-sm text-destructive">{words}</p>
        {words === LIST_FAILED_WORDS ? <Button variant="secondary" size="sm" className={TOUCH} loading={view.reading} onClick={p.onReadAgain}>Try again</Button> : null}
      </div>
    );
  }
  const { data } = found;
  const stopped = step.kind === "stopped" ? step.words : p.mayShare ? null : REFUSED_SHARE_WORDS;
  const block: Block | null = blockOf(data, view.archived);
  const acts = stopped === null && !view.busy;
  return (
    <div className="flex flex-col gap-4">
      <section aria-label="Who has the app now" className="flex flex-col gap-1">
        <h3 className="text-sm font-semibold text-foreground">Who has the app now</h3>
        {data.words.map((w) => <p key={w} className="break-words text-sm text-foreground">{w}</p>)}
        {/* The result of an act on a person, a team or everyone, beside the words that it changed. */}
        {stopped === null && view.notice ? <p aria-hidden className="break-words text-sm text-success">{view.notice}</p> : null}
        {view.old ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="alert" className="min-w-0 flex-1 basis-48 break-words text-sm text-destructive">{LIST_OLD_WORDS}</p>
            <Button variant="secondary" size="sm" className={TOUCH} loading={view.reading} onClick={p.onReadAgain}>Read again</Button>
          </div>
        ) : null}
      </section>
      {step.kind === "pick" || step.kind === "stopped" ? <Places data={data} ids={ids} mayAct={stopped === null} acts={acts} search={p.searchPlaces} onPlace={p.onPlace} /> : null}
      {step.kind === "place" ? (
        <PlacePanel step={step} data={data} busy={view.busy} problem={view.problem} rolesOn={p.rolesOn} panelId={ids.panel} app={p.app}
          onPress={p.onPress} onAgain={p.onAgain} onAsk={() => p.onFix("approval")} onCancel={p.onCancel} />
      ) : step.kind !== "pick" && step.kind !== "stopped" ? (
        <Panel step={step} view={view} rolesOn={p.rolesOn} panelId={ids.panel} onPress={p.onPress} onAgain={p.onAgain} onFix={p.onFix} onCancel={p.onCancel} />
      ) : (
        <section aria-labelledby={ids.people} className="flex flex-col gap-3">
          <h3 id={ids.people} tabIndex={-1} className="text-sm font-semibold text-foreground rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">People you share with</h3>
          {stopped !== null ? <p role={step.kind === "stopped" ? "alert" : undefined} className="break-words text-sm text-foreground">{stopped}</p> : null}
          {stopped === null && block ? (
            <Asked words={block.words} problem={view.problem} button={block.offer ? (
              <Button id={ids.fix} type="button" variant="secondary" size="sm" className={TOUCH} loading={view.busy || (block.offer === "read" && view.reading)} onClick={() => (block.offer === "read" ? p.onReadAgain() : p.onFix(block.offer as Offer))}>{block.offer === "read" ? "Try again" : offerWords(block.offer, view)}</Button>
            ) : null} />
          ) : null}
          {stopped === null && !block ? (
            <div className="flex flex-col gap-1">
              <label htmlFor={ids.field} className="text-xs text-muted-foreground">Share with a person</label>
              <SearchPicker id={ids.field} label="People" placeholder="Search a name or an email address" search={p.search}
                searchKey={data.people.map((x) => x.email).join(",")} searchEmpty openOnFocus={false} value={null} disabled={view.busy} className={TOUCH}
                errorText={() => "The search did not work. Type again to try once more."}
                onChange={(hit) => { if (hit) p.onStart("share", { email: hit.id, name: hit.name === hit.id ? null : hit.name }); }} />
            </div>
          ) : null}
          {data.people.length > 0 ? (
            <ul aria-label="People you share with" className="divide-y divide-border rounded-lg border border-border">
              {data.people.map((x) => {
                const who = subjectName(x.email, x.name);
                const about = personWords(x);
                return (
                  <AccessRow key={x.id} subject={x.email} icon="User" name={who.name} detail={who.detail}
                    action={x.mine && stopped === null ? (
                      <Button id={ids.remove(x.id)} type="button" variant="ghost" size="sm" className={TOUCH} disabled={!acts}
                        aria-label={`Remove your share with ${who.detail ? `${who.name} (${who.detail})` : who.name}`}
                        onClick={() => p.onStart("unshare", { email: x.email, name: x.name })}>
                        Remove
                      </Button>
                    ) : undefined}>
                    {about ? <span className="block break-words text-xs text-muted-foreground">{about}</span> : null}
                  </AccessRow>
                );
              })}
            </ul>
          ) : stopped === null && !block && data.noAccess === 0 ? <p className="text-sm text-muted-foreground">You share the app with no single person yet.</p> : null}
          {data.nextAfter !== null || view.after !== null ? (
            <div className="flex flex-wrap gap-2">
              {view.after !== null ? <Button variant="secondary" size="sm" className={TOUCH} disabled={view.reading} onClick={() => p.onPage(null)}>Back to the first people</Button> : null}
              {data.nextAfter !== null ? <Button variant="secondary" size="sm" className={TOUCH} loading={view.reading} onClick={() => p.onPage(data.nextAfter)}>Show the next people</Button> : null}
            </div>
          ) : null}
        </section>
      )}
      {/* One region, always there, so a screen reader hears each result. */}
      <p role="status" className="sr-only">{view.busy ? "Saving…" : view.notice}</p>
    </div>
  );
}

/** The kind of a step. A card of a place goes through its phases, and each one can take the focused button away. */
const kindKey = (step: Step): string => (step.kind === "place" ? `place ${step.phase}` : step.kind);

/**
 * The ids that can take the focus after a change of the view, the best one first, or null when the focus stays. It moves when
 * the kind of the step changes, and when an act ends: the button that the reader pressed was off while the act ran, so the
 * browser took the focus from it. `lost` says that nothing has the focus: "Try again" and the pages go off while they read.
 */
export function focusIds(before: ShareView, now: ShareView, ids: ReturnType<typeof shareIds>, lost = false): string[] | null {
  if (kindKey(before.step) === kindKey(now.step) && !(before.busy && !now.busy)) return lost && before.found && before.reading && !now.reading ? [ids.fix, ids.people] : null;
  if (now.step.kind !== "pick" && now.step.kind !== "stopped") return [ids.panel];
  const { step } = before;
  // A place that is still in the list gets its button back. Else the field of the places.
  if (step.kind === "place") return [...(step.act === "update" ? [ids.update(step.to.scope)] : []), ...(step.act !== "add" ? [ids.row(step.to.scope)] : []), ids.place, ids.places, ids.people];
  // After a removal that worked, the button of that person goes with the next read. The field stays.
  const user = step.kind !== "pick" && step.kind !== "stopped" && step.act === "unshare" && !now.notice && now.found?.kind === "ok"
    ? now.found.data.people.find((x) => x.email === step.who.email)?.id : undefined;
  return [...(user ? [ids.remove(user)] : []), ids.field, ids.fix, ids.people];
}

/** The tab with its ids. When a step or an act ends, the focus goes to the card, or back to the control that opened it. */
export default function AppShare(p: ShareTabProps) {
  const prefix = useId();
  const ids = shareIds(prefix);
  const { view } = p;
  const last = useRef<ShareView>(view);
  useEffect(() => {
    const on = document.activeElement;
    const at = focusIds(last.current, view, shareIds(prefix), !on || on === document.body || on.getAttribute("role") === "dialog");
    last.current = view;
    const to = at?.map((id) => document.getElementById(id)).find((el) => el && !(el as HTMLButtonElement).disabled);
    if (!to) return;
    to.focus({ preventScroll: true });
    (to.closest("section") ?? to).scrollIntoView({ block: "nearest" });
  }, [view, prefix]);
  return <ShareTab {...p} ids={ids} />;
}
