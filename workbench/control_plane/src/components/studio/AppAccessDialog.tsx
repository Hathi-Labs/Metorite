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
 * SHARE-3a-2 adds the sharing itself to this dialog, under "Who has the app now". Until then no word here
 * names a button for it.
 *
 * Focus: a control is off while a save runs, so the browser drops the focus. After each act the dialog
 * puts it back on the search field of the role.
 *
 * Fence: `AppAccessDialog.test.tsx`.
 */
import { useEffect, useId, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import Modal from "@/components/ui/Modal";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { fetchDirectory } from "@/lib/rooms";
import {
  type Answer, type RolesFlow, type RolesView,
  FIRST_VIEW, NO_DETAILS_WORDS, REFUSED_WORDS, createRolesFlow, markKey, readAudience, rolesState,
} from "@/lib/studio/appAccess";
import {
  type Audience, type Install, type RoleEntry, type SubjectKind,
  NOT_SHARED, PUBLISH_FIRST, andList, entriesOf, hiddenWords, kindOf, reachWords, roleHits, roleName, roleWords,
  sectionWords, shown, shownRoles, subjectName,
} from "@/lib/studio/appAccessModel";

/** The touch target of each control on a phone (44 px at the default density). */
const TOUCH = "max-sm:min-h-11 pointer-coarse:min-h-11";
const ICONS: Record<SubjectKind, string> = { everyone: "Building2", team: "Users", person: "User" };

/** The title of one way that the app reaches people. */
export function sectionTitle(i: Pick<Install, "kind" | "name">): string {
  if (i.kind === "org") return "Everyone in the company";
  if (i.kind === "group") return i.name ? `The team ${shown(i.name)}` : "A team";
  return "People you share the app with";
}

export interface RolesSectionProps {
  view: RolesView;
  search: (role: string, query: string) => Promise<SearchHit[]>;
  onAdd: (role: string, hit: SearchHit) => void;
  onRemove: (role: string, subject: string) => void;
  onRetry: () => void;
  onReadAgain: () => void;
  onLoad: () => void;
  /** The id of the search field of a role, for the focus after a save. */
  fieldId: (role: string) => string;
}

/** One name under a role. */
function Entry({ entry, role, view, onRemove, off }: {
  entry: RoleEntry; role: string; view: RolesView; onRemove: () => void; off: boolean;
}) {
  const { subject, change } = entry;
  const who = subjectName(subject, view.names[subject]);
  const mark = view.marks[markKey(role, subject)];
  // A name that waits has no fact of the server, and an old fact of a name can be wrong after a change.
  const reach = change ? null : reachWords(subject, view.answer?.reach?.[subject]);
  const waits = change === "add" ? "Not saved yet." : change === "remove" ? "Not removed yet." : null;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2" data-subject={subject}>
      <span className="flex min-w-0 flex-1 items-start gap-2">
        <Icon name={ICONS[kindOf(subject)]} className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0">
          <span className="block break-words text-sm text-foreground">{who.name}</span>
          {who.detail ? <span className="block break-all text-xs text-muted-foreground">{who.detail}</span> : null}
          {mark ? <span role="alert" className="block break-words text-xs text-destructive">{mark}</span> : null}
          {!mark && waits ? <span className="block text-xs text-muted-foreground">{view.busy ? "Saving…" : waits}</span> : null}
          {reach ? (
            <span className="block break-words text-xs text-muted-foreground" data-reach={reach.good ? "yes" : "no"}>{reach.words}</span>
          ) : null}
        </span>
      </span>
      {change === "remove" ? null : (
        <Button type="button" variant="ghost" size="sm" className={TOUCH} aria-label={`Remove ${who.name} from ${roleName(role)}`}
          disabled={off} onClick={onRemove}>
          Remove
        </Button>
      )}
    </li>
  );
}

/** What happened to the last change: why it is not saved, with the one next step, or that it is saved. */
function Result({ view, onRetry, onReadAgain }: Pick<RolesSectionProps, "view" | "onRetry" | "onReadAgain">) {
  const next = view.problem ? view.problem.next : view.noDetails ? "read" : null;
  const words = view.problem?.words ?? (view.noDetails ? NO_DETAILS_WORDS : null);
  if (!words) return view.notice && !view.busy ? <p aria-hidden className="text-xs text-success">{view.notice}</p> : null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-secondary/40 px-3 py-2">
      <p role="alert" className={`min-w-0 flex-1 basis-48 break-words text-sm ${view.problem ? "text-destructive" : "text-foreground"}`}>{words}</p>
      {next ? (
        <Button variant="secondary" size="sm" className={TOUCH} loading={view.busy} onClick={next === "read" ? onReadAgain : onRetry}>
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
  if (view.phase === "stopped") return <p role="alert" className="break-words text-sm text-foreground">{view.words}</p>;
  if (view.phase === "error") {
    return (
      <div className="flex flex-col items-start gap-2">
        <p role="alert" className="text-sm text-destructive">{view.words}</p>
        <Button variant="secondary" size="sm" className={TOUCH} onClick={p.onLoad}>Try again</Button>
      </div>
    );
  }
  if (!answer) return <SkeletonRows count={3} label="Loading the roles" />;
  const off = view.busy || view.problem?.next === "read";
  const roles = shownRoles(answer);
  const result = <Result view={view} onRetry={p.onRetry} onReadAgain={p.onReadAgain} />;
  return (
    <div className="flex flex-col gap-3">
      {sectionWords(answer, labels).map((words) => <p key={words} className="break-words text-sm text-foreground">{words}</p>)}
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
                    <Entry key={entry.subject} entry={entry} role={role} view={view} off={off} onRemove={() => p.onRemove(role, entry.subject)} />
                  ))}
                </ul>
              ) : null}
              <div className="flex flex-col gap-1 border-t border-border px-3 py-2">
                <label htmlFor={id} className="text-xs text-muted-foreground">
                  {entries.length === 0 ? "Nobody has this role yet. Add a person or a team" : "Add a person or a team"}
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
            <p className="break-words text-xs text-muted-foreground">
              {(answer.map[role] ?? []).map((s) => subjectName(s, view.names[s]).name).join(", ")}.
              {" "}This role does nothing now. Your next change here takes it out of the list.
            </p>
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

/** The roles of one install, with its flow. */
function Roles({ pkg, scope }: { pkg: string; scope: string }) {
  const [view, setView] = useState<RolesView>(FIRST_VIEW);
  const flow = useRef<RolesFlow | null>(null);
  const prefix = useId();
  const fieldId = (role: string) => `${prefix}-${role}`;
  /** The role of the last act: its field gets the focus when the act ends. */
  const focusRole = useRef<string | null>(null);
  useEffect(() => {
    const f = createRolesFlow(pkg, scope, { onChange: setView });
    flow.current = f;
    void f.load();
    return () => { f.dispose(); flow.current = null; };
  }, [pkg, scope]);
  useEffect(() => {
    if (view.busy || focusRole.current === null) return;
    document.getElementById(`${prefix}-${focusRole.current}`)?.focus();
    focusRole.current = null;
  }, [view.busy, prefix]);
  const act = (role: string, run: (f: RolesFlow) => Promise<void>) => {
    if (!flow.current) return;
    void run(flow.current);
    // The act of a name that was never saved ends at once, and its button is gone.
    if (flow.current.view().busy) focusRole.current = role;
    else document.getElementById(fieldId(role))?.focus();
  };
  return (
    <RolesSection view={view} fieldId={fieldId}
      search={async (role, query) => {
        const v = flow.current?.view();
        const current = v?.answer ? entriesOf(role, v.answer, v.changes).map((e) => e.subject) : [];
        return roleHits(await fetchDirectory(query), query, current);
      }}
      onAdd={(role, hit) => act(role, (f) => f.add(role, hit.id, hit.name))}
      onRemove={(role, subject) => act(role, (f) => f.remove(role, subject))}
      onRetry={() => { const role = view.changes[0]?.role; if (role) act(role, (f) => f.retry()); }}
      onReadAgain={() => { void flow.current?.readAgain(); }}
      onLoad={() => { void flow.current?.load(); }} />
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
    const refused = found.kind === "refused";
    return (
      <div className="flex flex-col items-start gap-2 p-4">
        <p role="alert" className="break-words text-sm text-destructive">{refused ? REFUSED_WORDS : "We could not load who can use this app."}</p>
        {refused ? null : <Button variant="secondary" size="sm" className={TOUCH} onClick={onRetry}>Try again</Button>}
      </div>
    );
  }
  const { words, installs, installsMore, liveVersion } = found.data;
  const about = (i: Install) => (
    <div className="flex flex-col gap-3">
      {i.hidden ? <p className="break-words text-sm text-foreground" data-hidden>{hiddenWords(i.hidden)}</p> : null}
      {versionWords(i, liveVersion) ? <p className="text-xs text-muted-foreground">{versionWords(i, liveVersion)}</p> : null}
      {roles(i.scope)}
    </div>
  );
  return (
    <div className="flex min-h-0 flex-col gap-4 overflow-y-auto p-4">
      <section aria-label="Who has the app now" className="flex flex-col gap-1">
        <h3 className="text-sm font-semibold text-foreground">Who has the app now</h3>
        {words.map((w) => <p key={w} className="break-words text-sm text-foreground">{w}</p>)}
      </section>
      <section aria-label="What each role can do" className="flex flex-col gap-3">
        <h3 className="text-sm font-semibold text-foreground">What each role can do</h3>
        {installs.length === 0 ? <p className="text-sm text-foreground">{liveVersion === null ? PUBLISH_FIRST : NOT_SHARED}</p> : null}
        {installs.length === 1 ? about(installs[0]) : null}
        {installs.length > 1 ? (
          <>
            <p className="break-words text-sm text-foreground">People get this app in more than one way: {andList(installs.map((i) => inSentence(sectionTitle(i))))}. Each way has its own roles.</p>
            {installs.map((i, n) => (
              <CollapsibleSection key={i.scope} label={`${sectionTitle(i)}${i.hidden ? " (does not count now)" : ""}`} defaultOpen={n === 0}
                className="border-t border-border pt-2">
                <div className="pt-2">{about(i)}</div>
              </CollapsibleSection>
            ))}
          </>
        ) : null}
        {installsMore > 0 ? <p className="text-xs text-muted-foreground">{installsMore} more {installsMore === 1 ? "team has" : "teams have"} the app and {installsMore === 1 ? "does" : "do"} not show here.</p> : null}
      </section>
    </div>
  );
}

export function AppAccessDialog({ pkg, name, onClose }: { pkg: string; name: string; onClose: () => void }) {
  const [found, setFound] = useState<Answer<Audience> | null>(null);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let alive = true;
    void readAudience(pkg).then((got) => { if (alive) setFound(got); });
    return () => { alive = false; };
  }, [pkg, turn]);
  return (
    <Modal open onClose={onClose} title="Who can use this app" description={shown(name)} icon="Users" size="2xl">
      <AppAccessBody found={found} onRetry={() => { setFound(null); setTurn((n) => n + 1); }}
        roles={(scope) => <Roles key={scope} pkg={pkg} scope={scope} />} />
    </Modal>
  );
}

/** The button of the owner bar. The caller mounts it for the owner only. It shows when the roles are on. */
export default function AppAccessButton({ pkg, name }: { pkg: string; name: string }) {
  const [on, setOn] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let alive = true;
    rolesState(pkg).then((shows) => { if (alive) setOn(shows); }, () => { if (alive) setOn(false); });
    return () => { alive = false; };
  }, [pkg]);
  if (!on) return null;
  return (
    <>
      <Button type="button" variant="secondary" size="sm" icon="Users" aria-haspopup="dialog" onClick={() => setOpen(true)}>Who can use this app</Button>
      {open ? <AppAccessDialog pkg={pkg} name={name} onClose={() => setOpen(false)} /> : null}
    </>
  );
}
