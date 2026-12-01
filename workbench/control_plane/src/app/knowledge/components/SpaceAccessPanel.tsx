"use client";

/**
 * "Who can see" one space (WS-61 KB-2r1, task 836). A section of Space
 * settings, for a manager of a space that is not a `me` space.
 *
 * It says the effect of the grants in plain words, then offers Everyone in
 * the org, the teams and the people, each with a level. The teams and people
 * use the one shared `SubjectPicker`. Only a holder of `knowledge:manage` gets
 * the Everyone control: for any other manager it is a fact, because the
 * gateway refuses that change with 403. A save that takes away Everyone asks
 * first. The words and the mapping are in `lib/spaceAccess.ts`.
 */

import { useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Button from "@/components/ui/Button";
import { SelectButton } from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import SubjectPicker, { type PickList } from "@/components/SubjectPicker";
import { useCachedResource } from "@/lib/useCachedResource";

import { KnowledgeError, getSpaceAccess, saveSpaceAccess } from "../lib/api";
import {
  ACCESS_LOAD_FAILED,
  ACCESS_SAVED,
  ACCESS_SAVE_FAILED,
  ALWAYS_MANAGE,
  LEVELS,
  LEVEL_LABEL,
  LEVEL_VERB,
  NO_ORG,
  ORG_LOCKED,
  accessError,
  accessSummary,
  draftOf,
  grantsOf,
  levelChoices,
  orgLabel,
  peopleOptions,
  removeOrgCopy,
  removesOrg,
  sameDraft,
  teamOptions,
  toggleSubject,
  type AccessDraft,
  type SpaceAccessRead,
} from "../lib/spaceAccess";
import type { Space, SpaceLevel } from "../lib/types";

export default function SpaceAccessPanel({ space }: { space: Space }) {
  const read = useCachedResource<SpaceAccessRead>(`knowledge/spaces/${space.id}/grants`, () =>
    getSpaceAccess(space.id),
  );
  const data = read.data;
  return (
    <section
      aria-labelledby={`space-access-${space.id}`}
      className="border-t border-border"
      data-space-access={space.id}
    >
      <div className="space-y-1 px-4 pt-4">
        <h3 id={`space-access-${space.id}`} className="text-sm font-semibold text-foreground">
          Who can see
        </h3>
      </div>
      {data ? (
        <AccessEditor key={space.id} space={space} read={data} onSaved={read.refresh} />
      ) : read.error ? (
        <div role="alert" className="flex flex-wrap items-center gap-2 px-4 py-3 text-xs text-destructive">
          <span className="min-w-0 break-words">{ACCESS_LOAD_FAILED} {read.error}</span>
          <Button variant="secondary" size="sm" icon="RefreshCw" onClick={read.refresh}>
            Try again
          </Button>
        </div>
      ) : (
        <div role="status" aria-label="Loading who can see this space" className="px-4 py-3">
          <SkeletonRows count={3} />
        </div>
      )}
    </section>
  );
}

function AccessEditor({
  space,
  read,
  onSaved,
}: {
  space: Space;
  read: SpaceAccessRead;
  onSaved: () => void;
}) {
  const [saved, setSaved] = useState<AccessDraft>(() => draftOf(read));
  const [draft, setDraft] = useState<AccessDraft>(saved);
  const [query, setQuery] = useState("");
  const [saving, setSaving] = useState(false);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [seen, setSeen] = useState(read);

  // Adjusted during render. A newer read (the cache painted first, then the
  // gateway answered) replaces the draft only while the manager changed nothing.
  if (seen !== read) {
    setSeen(read);
    if (sameDraft(saved, draft)) {
      const next = draftOf(read);
      setSaved(next);
      setDraft(next);
    }
  }

  const stale = new Set(read.grants.filter((g) => g.known === false).map((g) => g.subject));
  const stored = new Map(read.grants.map((g) => [g.subject, g.level]));
  const unchanged = sameDraft(saved, draft);

  function change(next: AccessDraft) {
    setError(null);
    setDone(false);
    setDraft(next);
  }

  const teams: PickList = { options: teamOptions(read, draft), loading: false, error: null, onRetry: () => {} };
  const people: PickList = { options: peopleOptions(read, draft), loading: false, error: null, onRetry: () => {} };

  function levelControl(subject: string, current: SpaceLevel, set: (level: SpaceLevel) => void, name: string) {
    const choices = levelChoices(stored.get(subject), stale.has(subject));
    return (
      <SelectButton
        label={`Level for ${name}`}
        value={current}
        options={choices.map((level) => ({ value: level, label: LEVEL_LABEL[level] }))}
        onChange={(value) => set(value as SpaceLevel)}
        defaultValue={current}
        disabled={saving}
        widthClass="w-28 shrink-0"
      />
    );
  }

  async function save() {
    setAsking(false);
    setSaving(true);
    setError(null);
    try {
      const out = await saveSpaceAccess(space.id, grantsOf(draft));
      const next = draftOf(out);
      setSaved(next);
      setDraft(next);
      setDone(true);
      onSaved();
    } catch (err) {
      const status = err instanceof KnowledgeError ? err.status : null;
      setError(accessError(status, err instanceof KnowledgeError ? err.message : "", ACCESS_SAVE_FAILED));
    }
    setSaving(false);
  }

  const confirm = removeOrgCopy(read, space.name);
  const orgName = orgLabel(read.org_name);

  return (
    <div className="flex flex-col">
      <div className="space-y-3 px-4 pb-3 pt-1">
        <p role="status" className="text-sm text-foreground" data-access-summary="">
          {accessSummary(draft, read)}
        </p>
        <p className="text-xs text-muted-foreground">{ALWAYS_MANAGE}</p>
        <div className="space-y-1">
          <p className="text-xs font-semibold text-foreground">{orgName}</p>
          {read.can_change_org ? (
            <SelectButton
              label={`Access for ${orgName}`}
              value={draft.org ?? NO_ORG}
              options={[
                { value: NO_ORG, label: "No access" },
                ...LEVELS.map((level) => ({ value: level, label: LEVEL_LABEL[level] })),
              ]}
              onChange={(value) => change({ ...draft, org: value === NO_ORG ? null : (value as SpaceLevel) })}
              defaultValue={draft.org ?? NO_ORG}
              disabled={saving}
              widthClass="w-full"
            />
          ) : (
            <p className="text-xs text-muted-foreground" data-org-locked="">
              {draft.org ? `${orgName} ${LEVEL_VERB[draft.org]}.` : `${orgName} has no access.`} {ORG_LOCKED}
            </p>
          )}
        </div>
        <SubjectPicker
          title="Teams"
          list={teams}
          picked={Object.keys(draft.groups)}
          onToggle={(slug) => change({ ...draft, groups: toggleSubject(draft.groups, slug) })}
          empty="No teams yet. An admin adds teams in Settings."
          disabled={saving}
          trailing={(slug) =>
            levelControl(
              `group:${slug}`,
              draft.groups[slug],
              (level) => change({ ...draft, groups: { ...draft.groups, [slug]: level } }),
              slug,
            )
          }
        />
        <SubjectPicker
          title="People"
          list={people}
          picked={Object.keys(draft.people)}
          query={query}
          onQuery={setQuery}
          onToggle={(email) => change({ ...draft, people: toggleSubject(draft.people, email) })}
          empty="No members yet."
          disabled={saving}
          trailing={(email) =>
            levelControl(
              email,
              draft.people[email],
              (level) => change({ ...draft, people: { ...draft.people, [email]: level } }),
              email,
            )
          }
        />
      </div>
      {error ? (
        <p
          role="alert"
          className="break-words border-t border-destructive/30 bg-destructive/10 px-4 py-2 text-xs text-destructive"
        >
          {error}
        </p>
      ) : null}
      <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
        {done && unchanged ? (
          <span role="status" className="mr-auto text-xs text-muted-foreground">
            {ACCESS_SAVED}
          </span>
        ) : null}
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={saving || unchanged}
          onClick={() => change(saved)}
        >
          Undo changes
        </Button>
        <Button
          type="button"
          size="sm"
          loading={saving}
          disabled={saving || unchanged}
          onClick={() => (removesOrg(saved, draft) ? setAsking(true) : void save())}
        >
          Save access
        </Button>
      </footer>
      <ConfirmDialog
        open={asking}
        title={confirm.title}
        body={confirm.body}
        confirmLabel={confirm.confirmLabel}
        confirmVariant="destructive"
        emphasis="cancel"
        defaultFocus="cancel"
        icon="Users"
        onConfirm={() => void save()}
        onCancel={() => setAsking(false)}
      />
    </div>
  );
}
