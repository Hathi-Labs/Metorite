"use client";

/**
 * The button and the dialog "Who can use this app" (WS-STU SHARE-1g-2, task 6601), for the owner of a
 * Studio app. It is dark behind `STUDIO_APP_ROLES_ORGS` of the gateway: with the flag off, the roles
 * route answers 404 and the button does not show.
 *
 * The owner sees who has the app, then each role with what it opens and who holds it. A pick gives the
 * role at once, and Remove takes it back at once. Each act shows the list that the server saved.
 *
 * The dialog decides no right and no reach. `lib/studio/appAccess.ts` holds the calls and the rules of a
 * save. `lib/studio/appAccessModel.ts` holds the words. This file only draws.
 *
 * An app can reach people in more than one way: the whole company, a team, and single people. Each way
 * has its own roles, so each one has a section. With one way there is one section, and it is open.
 *
 * SHARE-3a-2a (task 6861): with `NEXT_PUBLIC_STUDIO_SHARE` on, `AppShareDialog` draws the window. It has two tabs: the
 * sharing (`AppShare.tsx`) and the roles of this file. With the roles off, it has the sharing only. Off, `AppAccessDialog`
 * draws the window as before, and no word there names a button for a share.
 *
 * Focus: a control is off while a save runs, so the browser drops the focus. After each act the dialog
 * puts it on a control that works (`focusOf`): "Try again" or "Read again" when the act needs one, "Close" when the
 * section stopped, and else the search field of the role. The words of a problem scroll into view with it.
 *
 * Fence: `AppAccessDialog.test.tsx`.
 */
import { useEffect, useId, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Tabs from "@/components/Tabs";
import AccessRow, { TOUCH } from "@/components/studio/AccessRow";
import AppShare from "@/components/studio/AppShare";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import type { AppWords } from "@/components/studio/AppPlace";
import Modal from "@/components/ui/Modal";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { type DirectoryEntry, fetchDirectory } from "@/lib/rooms";
import {
  type Answer, type RolesFlow, type RolesView,
  FIRST_VIEW, GONE_WORDS, NO_DETAILS_WORDS, REFUSED_WORDS, SIGNED_OUT_WORDS, createRolesFlow, markKey, readAudience, rolesState,
} from "@/lib/studio/appAccess";
import {
  type Audience, type Install, type RoleEntry, type SubjectKind,
  NOT_SHARED, OPEN_TAB, PUBLISH_FIRST, PUBLISH_THEN_SHARE, ROLES_TAB, SHARE_THERE, andList, entriesOf, installHiddenWords, kindOf,
  placeHits, reachWords, roleHits, roleName, roleWords, sectionWords, shown, shownRoles, subjectName,
} from "@/lib/studio/appAccessModel";
import { type ShareFlow, type ShareView, FIRST_SHARE_VIEW, createShareFlow } from "@/lib/studio/appShare";
import { type RolesState, buttonShows, mayShareApp, rolesKnown, shareHits, showsRolesTab, teamName } from "@/lib/studio/appShareModel";
import { SHARE_ON } from "@/lib/studio/shareFlag";

const ICONS: Record<SubjectKind, string> = { everyone: "Building2", team: "Users", person: "User" };

/** The title of one way that the app reaches people. */
export function sectionTitle(i: Pick<Install, "kind" | "name">): string {
  if (i.kind === "org") return "Everyone in the company";
  if (i.kind === "group") return i.name ? teamName(i.name).replace(/^./, (c) => c.toUpperCase()) : "A team";
  return "People you share the app with";
}

export interface RolesSectionProps {
  view: RolesView;
  search: (role: string, query: string) => Promise<SearchHit[]>;
  onAdd: (role: string, hit: SearchHit) => void;
  onRemove: (role: string, subject: string) => void;
  /** Keep a name whose removal is not saved. */
  onKeep: (role: string, subject: string) => void;
  onClose: () => void;
  onRetry: () => void;
  onReadAgain: () => void;
  onLoad: () => void;
  /** The id of the search field of a role, for the focus after a save. */
  fieldId: (role: string) => string;
  /** The window shares the app too, so the words name its other tab (SHARE-3a-2a). */
  share?: boolean;
}

/** The key of `fieldId` for the one next step of a section: "Try again", "Read again" or "Close". No role has this name. */
export const NEXT_KEY = "+next";

/** The control that gets the focus when an act ends, as the key of `fieldId`. It is on the screen, and it is not off. */
export function focusOf(view: RolesView): string {
  if (view.phase !== "ready" || view.problem?.next) return NEXT_KEY;
  const roles = view.answer ? shownRoles(view.answer) : [];
  // With no role to show there is no field. The dialog then keeps its own focus.
  return view.role !== null && roles.includes(view.role) ? view.role : roles[0] ?? NEXT_KEY;
}

/** One name under a role. */
function Entry({ entry, role, view, onRemove, onKeep, off, share }: {
  entry: RoleEntry; role: string; view: RolesView; onRemove: () => void; onKeep: () => void; off: boolean; share?: boolean;
}) {
  const { subject, change } = entry;
  const who = subjectName(subject, view.names[subject]);
  const mark = view.marks[markKey(role, subject)];
  // A name that waits has no fact of the server, and an old fact of a name can be wrong after a change.
  const reach = change ? null : reachWords(subject, view.answer?.reach?.[subject], share);
  // Two people can have one name, so the name of a button holds the address too.
  const whole = who.detail ? `${who.name} (${who.detail})` : who.name;
  const waits = change === "add" ? "Not saved yet." : change === "remove" ? "Not removed yet." : null;
  return (
    <AccessRow subject={subject} icon={ICONS[kindOf(subject)]} name={who.name} detail={who.detail} action={
      change === "remove" ? (view.busy ? null : (
        <Button type="button" variant="ghost" size="sm" className={TOUCH} aria-label={`Keep ${whole} in ${roleName(role)}`}
          disabled={off} onClick={onKeep}>
          Keep
        </Button>
      )) : (
        <Button type="button" variant="ghost" size="sm" className={TOUCH} aria-label={`Remove ${whole} from ${roleName(role)}`}
          disabled={off} onClick={onRemove}>
          Remove
        </Button>
      )}>
          {mark ? <span role="alert" className="block break-words text-xs text-destructive">{mark}</span> : null}
          {!mark && waits ? <span className="block text-xs text-muted-foreground">{view.busy ? "Saving…" : waits}</span> : null}
          {reach ? (
            <span className="block break-words text-xs text-muted-foreground" data-reach={reach.good ? "yes" : "no"}>{reach.words}</span>
          ) : null}
    </AccessRow>
  );
}

/** What happened to the last change: why it is not saved, with the one next step, or that it is saved. */
function Result({ view, onRetry, onReadAgain, nextId }: Pick<RolesSectionProps, "view" | "onRetry" | "onReadAgain"> & { nextId: string }) {
  const next = view.problem ? view.problem.next : view.noDetails ? "read" : null;
  const words = view.problem?.words ?? (view.noDetails ? NO_DETAILS_WORDS : null);
  if (!words) return view.notice && !view.busy ? <p aria-hidden className="text-xs text-success">{view.notice}</p> : null;
  return (
    <div data-result className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-secondary/40 px-3 py-2">
      <p role="alert" className={`min-w-0 flex-1 basis-48 break-words text-sm ${view.problem ? "text-destructive" : "text-foreground"}`}>{words}</p>
      {next ? (
        <Button id={nextId} variant="secondary" size="sm" className={TOUCH} loading={view.busy} onClick={next === "read" ? onReadAgain : onRetry}>
          {next === "read" ? "Read again" : "Try again"}
        </Button>
      ) : null}
    </div>
  );
}

/** The roles of one install, from one state. It holds no call, so a test draws each state. */
export function RolesSection(p: RolesSectionProps) {
  const { view } = p;
  const { answer, labels } = view;
  if (view.phase === "stopped") {
    return (
      <div className="flex flex-col items-start gap-2">
        <p role="alert" className="break-words text-sm text-foreground">{view.words}</p>
        <Button id={p.fieldId(NEXT_KEY)} variant="secondary" size="sm" className={TOUCH} onClick={p.onClose}>Close</Button>
      </div>
    );
  }
  if (view.phase === "error") {
    return (
      <div className="flex flex-col items-start gap-2">
        <p role="alert" className="text-sm text-destructive">{view.words}</p>
        <Button id={p.fieldId(NEXT_KEY)} variant="secondary" size="sm" className={TOUCH} onClick={p.onLoad}>Try again</Button>
      </div>
    );
  }
  if (!answer) return <SkeletonRows count={3} label="Loading the roles" />;
  const off = view.busy || view.problem?.next === "read";
  const roles = shownRoles(answer);
  const result = <Result view={view} onRetry={p.onRetry} onReadAgain={p.onReadAgain} nextId={p.fieldId(NEXT_KEY)} />;
  return (
    <div className="flex flex-col gap-3">
      {sectionWords(answer, labels, p.share).map((words) => <p key={words} className="break-words text-sm text-foreground">{words}</p>)}
      {view.role !== null && roles.includes(view.role) ? null : result}
      <ul aria-label="Roles" className="flex flex-col gap-3">
        {roles.map((role) => {
          const about = roleWords(role, answer, labels);
          const entries = entriesOf(role, answer, view.changes);
          const id = p.fieldId(role);
          return (
            <li key={role} data-role={role} className="rounded-lg border border-border">
              <div className="flex flex-col gap-1 px-3 py-2">
                <h4 className="break-words text-sm font-medium text-foreground">{roleName(role)}</h4>
                {about?.rows.map((row) => (
                  <p key={row.object} className="break-words text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">{row.label}:</span> {row.words}
                  </p>
                ))}
                {about?.note ? <p className="break-words text-xs text-muted-foreground">{about.note}</p> : null}
              </div>
              {entries.length > 0 ? (
                <ul aria-label={`Who is ${roleName(role)}`} className="divide-y divide-border border-t border-border">
                  {entries.map((entry) => (
                    <Entry key={entry.subject} entry={entry} role={role} view={view} off={off} share={p.share}
                      onRemove={() => p.onRemove(role, entry.subject)} onKeep={() => p.onKeep(role, entry.subject)} />
                  ))}
                </ul>
              ) : null}
              <div className="flex flex-col gap-1 border-t border-border px-3 py-2">
                <label htmlFor={id} className="text-xs text-muted-foreground">
                  {entries.length === 0 ? "Nobody has this role yet. " : ""}{p.share ? "Give this role to a person or a team. A role does not share the app." : "Add a person or a team"}
                </label>
                <SearchPicker id={id} label="People and teams" placeholder="Search a name or an email address"
                  search={(query) => p.search(role, query)} searchKey={entries.map((e) => e.subject).join(",")}
                  searchEmpty openOnFocus={false} value={null} disabled={off} className={TOUCH}
                  errorText={() => "The search did not work. Type again to try once more."}
                  onChange={(hit) => { if (hit) p.onAdd(role, hit); }} />
                {view.role === role ? result : null}
              </div>
            </li>
          );
        })}
        {answer.gone.map((role) => (
          <li key={role} data-role={role} data-gone className="rounded-lg border border-border px-3 py-2">
            <h4 className="flex flex-wrap items-center gap-2 text-sm font-medium text-foreground">
              <span className="min-w-0 break-words">{roleName(role)}</span>
              <Badge tone="neutral">No longer in the app</Badge>
            </h4>
            <ul aria-label={`Who had ${roleName(role)}`}>
              {(answer.map[role] ?? []).map((s) => {
                const who = subjectName(s, view.names[s]);
                return <li key={s} className="break-words text-xs text-foreground">{who.name}{who.detail ? <span className="text-muted-foreground"> {who.detail}</span> : null}</li>;
              })}
            </ul>
            <p className="break-words text-xs text-muted-foreground">This role does nothing now. Your next change here takes it out of the list.</p>
          </li>
        ))}
      </ul>
      {/* One region, always there, so a screen reader hears each result. */}
      <p role="status" className="sr-only">
        {view.busy ? "Saving…" : view.noDetails ? "" : view.notice}
      </p>
    </div>
  );
}

type Directory = (query: string) => Promise<DirectoryEntry[]>;

/**
 * The directory of one open of the dialog. Each role has a search field, and each one asks for the first names. So one
 * query goes out once, and the fields share the answer. A failed query goes out again.
 */
export function sharedDirectory(ask: Directory = fetchDirectory): Directory {
  const asked = new Map<string, Promise<DirectoryEntry[]>>();
  return (query) => {
    const key = query.trim().toLowerCase();
    const held = asked.get(key);
    if (held) return held;
    const now = ask(query);
    asked.set(key, now);
    now.catch(() => asked.delete(key));
    return now;
  };
}

/** A way that went while its roles were on the screen (SHARE-3a-2b). */
export function WayGone({ onAgain }: { onAgain: () => void }) {
  return (
    <div className="flex flex-col items-start gap-2">
      <p role="status" className="break-words text-sm text-foreground">{WAY_GONE_WORDS}</p>
      <Button variant="secondary" size="sm" className={TOUCH} onClick={onAgain}>Read again</Button>
    </div>
  );
}

/** The roles of one install, with its flow. */
function Roles({ pkg, scope, directory, onClose, share = false, turn = 0, onGone }: {
  pkg: string; scope: string; directory: Directory; onClose: () => void; share?: boolean;
  /** It moves when the reader changed the audience in the other tab, so the roles are read again. */
  turn?: number;
  /** The way went. The window that shares reads the audience again, and this section leaves with it. */
  onGone?: () => void;
}) {
  const [view, setView] = useState<RolesView>(FIRST_VIEW);
  const flow = useRef<RolesFlow | null>(null);
  const prefix = useId();
  const fieldId = (role: string) => `${prefix}-${role}`;
  /** An act of the owner runs. When it ends, a control that works gets the focus. */
  const acted = useRef(false);
  const tellGone = useRef(onGone);
  useEffect(() => { tellGone.current = onGone; }, [onGone]);
  useEffect(() => {
    const f = createRolesFlow(pkg, scope, { onChange: setView, share });
    flow.current = f;
    void f.load();
    return () => { f.dispose(); flow.current = null; };
  }, [pkg, scope, share]);
  useEffect(() => { if (turn > 0) void flow.current?.refresh(); }, [turn]);
  const gone = share && view.phase === "stopped" && view.words === GONE_WORDS;
  useEffect(() => { if (gone) tellGone.current?.(); }, [gone]);
  useEffect(() => {
    if (!acted.current || view.busy || view.phase === "loading") return;
    acted.current = false;
    const to = document.getElementById(`${prefix}-${focusOf(view)}`);
    to?.focus({ preventScroll: true });
    // A problem can sit below the end of a phone screen. The words come into view with the control.
    (to?.closest("[data-result]") ?? to)?.scrollIntoView({ block: "nearest" });
  }, [view, prefix]);
  const act = (run: (f: RolesFlow) => Promise<void> | void) => {
    if (!flow.current) return;
    acted.current = true;
    void run(flow.current);
  };
  // The window reads who has the app now. A read that fails leaves this button, and never "Close this window".
  if (gone) return <WayGone onAgain={() => tellGone.current?.()} />;
  return (
    <RolesSection view={view} fieldId={fieldId} share={share}
      search={async (role, query) => {
        const v = flow.current?.view();
        const current = v?.answer ? entriesOf(role, v.answer, v.changes).map((e) => e.subject) : [];
        return roleHits(await directory(query), query, current);
      }}
      onAdd={(role, hit) => act((f) => f.add(role, hit.id, hit.name))}
      onRemove={(role, subject) => act((f) => f.remove(role, subject))}
      onKeep={(role, subject) => act((f) => f.cancel(role, subject))}
      onRetry={() => act((f) => f.retry())} onReadAgain={() => act((f) => f.readAgain())} onLoad={() => act((f) => f.load())} onClose={onClose} />
  );
}

/** A title inside a sentence: "The team Sales" gives "the team Sales". Each title starts with our own word. */
const inSentence = (title: string): string => title.charAt(0).toLowerCase() + title.slice(1);

/** The version of one install, when it is not the newest one. */
const versionWords = (i: Install, live: number | null): string | null =>
  (i.older && i.version !== null && live !== null ? `These people have version ${i.version} of the app. The newest version is ${live}.` : null);

/** What the dialog holds, from the answer of the audience route. `roles` draws the roles of one install. */
export function AppAccessBody({ found, onRetry, roles }: {
  found: Answer<Audience> | null; onRetry: () => void; roles: (scope: string) => React.ReactNode;
}) {
  if (!found) return <div className="p-4"><SkeletonRows count={4} label="Loading who can use this app" /></div>;
  if (found.kind !== "ok") {
    const refused = found.kind === "refused" || found.kind === "signedOut";
    return (
      <div className="flex flex-col items-start gap-2 p-4">
        <p role="alert" className="break-words text-sm text-destructive">{found.kind === "signedOut" ? SIGNED_OUT_WORDS : refused ? REFUSED_WORDS : "We could not load who can use this app."}</p>
        {refused ? null : <Button variant="secondary" size="sm" className={TOUCH} onClick={onRetry}>Try again</Button>}
      </div>
    );
  }
  return (
    <div className="flex min-h-0 flex-col gap-4 overflow-y-auto p-4">
      <section aria-label="Who has the app now" className="flex flex-col gap-1">
        <h3 className="text-sm font-semibold text-foreground">Who has the app now</h3>
        {found.data.words.map((w) => <p key={w} className="break-words text-sm text-foreground">{w}</p>)}
      </section>
      <RolesPart data={found.data} roles={roles} />
    </div>
  );
}

/** The roles of each way that the app reaches people. */
export function RolesPart({ data, roles, share = false }: { data: Audience; roles: (scope: string) => React.ReactNode; share?: boolean }) {
  const { installs, installsMore, liveVersion } = data;
  const about = (i: Install) => (
    <div className="flex flex-col gap-3">
      {i.hidden ? <p className="break-words text-sm text-foreground" data-hidden>{installHiddenWords(i.hidden)}</p> : null}
      {versionWords(i, liveVersion) ? <p className="text-xs text-muted-foreground">{versionWords(i, liveVersion)}</p> : null}
      {roles(i.scope)}
    </div>
  );
  return (
      <section aria-label="What each role can do" className="flex flex-col gap-3">
        <h3 className="text-sm font-semibold text-foreground">What each role can do</h3>
        {installs.length === 0 ? <p className="text-sm text-foreground">{liveVersion === null ? (share ? PUBLISH_THEN_SHARE : PUBLISH_FIRST) : share ? `${NOT_SHARED} ${SHARE_THERE}` : NOT_SHARED}</p> : null}
        {installs.length === 1 ? about(installs[0]) : null}
        {installs.length > 1 ? (
          <>
            <p className="break-words text-sm text-foreground">People get this app in more than one way: {andList(installs.map((i) => inSentence(sectionTitle(i))))}. Each way has its own roles.</p>
            {installs.map((i, n) => (
              <CollapsibleSection key={i.scope} heading="section" label={`${sectionTitle(i)}${i.hidden ? " (does not count now)" : ""}`} defaultOpen={n === 0}
                className="border-t border-border pt-2">
                <div className="pt-2">{about(i)}</div>
              </CollapsibleSection>
            ))}
          </>
        ) : null}
        {installsMore > 0 ? <p className="text-xs text-muted-foreground">{installsMore} more {installsMore === 1 ? "team has" : "teams have"} the app and {installsMore === 1 ? "does" : "do"} not show here.</p> : null}
      </section>
  );
}

export function AppAccessDialog({ pkg, name, onClose }: { pkg: string; name: string; onClose: () => void }) {
  const [found, setFound] = useState<Answer<Audience> | null>(null);
  const [turn, setTurn] = useState(0);
  const [directory] = useState(sharedDirectory);
  useEffect(() => {
    let alive = true;
    void readAudience(pkg).then((got) => { if (alive) setFound(got); });
    return () => { alive = false; };
  }, [pkg, turn]);
  return (
    <Modal open onClose={onClose} title="Who can use this app" description={shown(name)} icon="Users" size="2xl">
      <AppAccessBody found={found} onRetry={() => { setFound(null); setTurn((n) => n + 1); }}
        roles={(scope) => <Roles key={scope} pkg={pkg} scope={scope} directory={directory} onClose={onClose} />} />
    </Modal>
  );
}

export const WAY_GONE_WORDS = "The app is not shared in this way any more, so there is no role to give here.";
const ROLES_FAILED_WORDS = "What each person can do did not load.";
const SHARE_TABS = [{ id: "open", label: OPEN_TAB }, { id: "roles", label: ROLES_TAB }];

/**
 * The window that also shares the app (SHARE-3a-2a). Each tab stays in the page while the other one shows, so a change of a
 * role that is not saved does not go away. After a share or a removal, the roles are read again.
 */
export function AppShareDialog({ pkg, name, onClose, app }: { pkg: string; name: string; onClose: () => void; app?: AppWords }) {
  const { access } = useAccess();
  const mayShare = mayShareApp(access);
  const [view, setView] = useState<ShareView>(FIRST_SHARE_VIEW);
  const flow = useRef<ShareFlow | null>(null);
  const [tab, setTab] = useState("open");
  const [directory] = useState(sharedDirectory);
  const [roles, setRoles] = useState<RolesState>("loading");
  const panel = useId();
  useEffect(() => {
    const f = createShareFlow(pkg, { onChange: setView });
    flow.current = f;
    void f.read(null);
    return () => { f.dispose(); flow.current = null; };
  }, [pkg]);
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    let alive = true;
    rolesState(pkg).then((on) => { if (alive) setRoles(on ? "on" : "off"); }, () => { if (alive) setRoles("failed"); });
    return () => { alive = false; };
  }, [pkg, asked]);
  const data = view.found?.kind === "ok" ? view.found.data : null;
  const both = showsRolesTab(mayShare, roles, data);
  const opens = !both || tab === "open";
  return (
    <Modal open onClose={onClose} title="Who can use this app" description={shown(name)} icon="Users" size="2xl">
      <div className="flex min-h-0 flex-col">
        {both ? <Tabs tabs={SHARE_TABS} activeTab={tab} onTabChange={setTab} variant="underline" panelId={panel} /> : null}
        <div id={panel} role={both ? "tabpanel" : undefined} aria-labelledby={both ? `${panel}-tab-${tab}` : undefined} className="min-h-0 overflow-y-auto p-4">
          <div hidden={!opens}>
            <AppShare view={view} mayShare={mayShare} rolesOn={rolesKnown(roles)}
              search={async (query) => {
                const entries = await directory(query);
                const now = flow.current?.view().found;
                return shareHits(entries, now?.kind === "ok" ? now.data : null, access.email);
              }}
              searchPlaces={async (query) => {
                const entries = await directory(query);
                const now = flow.current?.view().found;
                return placeHits(entries, query, now?.kind === "ok" ? now.data.installs.map((i) => i.scope) : []);
              }}
              app={app} onPlace={(act, to) => void flow.current?.place(act, to)}
              onStart={(act, who) => void flow.current?.start(act, who)} onPress={() => void flow.current?.press()} onAgain={() => void flow.current?.again()}
              onFix={(offer) => void flow.current?.fix(offer)} onCancel={() => flow.current?.cancel()}
              onPage={(after) => void flow.current?.read(after)} onReadAgain={() => void flow.current?.read()} />
            {mayShare && roles === "failed" ? (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                <p role="alert" className="min-w-0 flex-1 basis-48 break-words text-sm text-destructive">{ROLES_FAILED_WORDS}</p>
                <Button variant="secondary" size="sm" className={TOUCH} onClick={() => setAsked((n) => n + 1)}>Try again</Button>
              </div>
            ) : null}
          </div>
          {both && data ? (
            <div hidden={opens}>
              <RolesPart data={data} share roles={(scope) => <Roles key={scope} pkg={pkg} scope={scope} directory={directory} onClose={onClose} share turn={view.acts} onGone={() => void flow.current?.read()} />} />
            </div>
          ) : null}
        </div>
      </div>
    </Modal>
  );
}

/** The window that the button opens. */
export const accessWindow = (share: boolean, { app, ...p }: { pkg: string; name: string; onClose: () => void; app?: AppWords }) =>
  (share ? <AppShareDialog {...p} app={app} /> : <AppAccessDialog {...p} />);

/** The button of the owner bar. The caller mounts it for the owner only. It shows when the roles are on. With the sharing on, it always shows. */
export default function AppAccessButton({ pkg, name, share = SHARE_ON, app }: { pkg: string; name: string; share?: boolean; app?: AppWords }) {
  /** The roles are on. Null while that is not known. */
  const [on, setOn] = useState<boolean | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let alive = true;
    // With the sharing on, this read only makes the window open with its tabs.
    rolesState(pkg).then((shows) => { if (alive) setOn(shows); }, () => { if (alive) setOn(false); });
    return () => { alive = false; };
  }, [pkg]);
  if (!buttonShows(share, on)) return null;
  return (
    <>
      <Button type="button" variant="secondary" size="sm" icon="Users" aria-haspopup="dialog" onClick={() => setOpen(true)}>Who can use this app</Button>
      {open ? accessWindow(share, { pkg, name, app, onClose: () => setOpen(false) }) : null}
    </>
  );
}
