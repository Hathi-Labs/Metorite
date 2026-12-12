"use client";

/**
 * Settings, Tags (CRX 6e, task 6132): a CRM admin renames, colours and deletes the
 * tags of the company. A delete asks first, with the count of the records. The
 * page mounts it with `CRM_TAGS_ORGS` on only.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import { failureWords } from "@/lib/failureWords";
import { ACCENT_HUES } from "@/lib/statusAccent";

import { TRY_AGAIN } from "../lib/api";
import * as tg from "../lib/tags";
import type { Tag } from "../lib/tags";
import { useTags } from "../lib/useTags";
import { Card, STATE_ROW } from "./SettingsCards";

const COLORS = ACCENT_HUES.map((hue) => ({ value: hue, label: hue[0].toUpperCase() + hue.slice(1), swatch: hue }));

export type TagHandlers = {
  /** False: it did not save, so the box stays with the name. */
  onRename: (tag: Tag, name: string) => Promise<boolean>;
  onColor: (tag: Tag, color: string) => void;
  onDelete: (tag: Tag) => void;
};

function TagRow({ tag, busy, handlers }: { tag: Tag; busy: boolean; handlers: TagHandlers }) {
  const [draft, setDraft] = useState<string | null>(null);
  const name = (draft ?? "").trim();
  if (draft !== null) {
    return (
      <li className="px-4 py-3">
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy || !name) return;
            if (name === tag.name || (await handlers.onRename(tag, name))) setDraft(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") setDraft(null);
          }}
        >
          <Input
            autoFocus
            className="min-w-0 flex-1 basis-40"
            value={draft}
            maxLength={tg.TAG_NAME_MAX}
            aria-label={`New name of ${tag.name}`}
            onChange={(e) => setDraft(e.target.value)}
          />
          <Button type="submit" size="sm" disabled={busy || !name}>
            Save name
          </Button>
          <Button variant="ghost" size="sm" type="button" onClick={() => setDraft(null)}>
            Cancel
          </Button>
        </form>
      </li>
    );
  }
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
      <div className="flex min-w-0 flex-1 basis-40 items-center gap-2">
        <span className={`min-w-0 truncate rounded-md px-2 py-0.5 text-xs ${tg.tagChip(tag.color)}`} title={tag.name}>
          {tag.name}
        </span>
        <span className="shrink-0 text-xs text-muted-foreground">{tg.recordsText(tag.records ?? 0)}</span>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        <SelectButton
          label={`Colour of ${tag.name}`}
          widthClass="w-28"
          value={tag.color}
          options={COLORS}
          disabled={busy}
          onChange={(color) => color !== tag.color && handlers.onColor(tag, color)}
        />
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => setDraft(tag.name)}>
          Rename
        </Button>
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => handlers.onDelete(tag)}>
          Delete
        </Button>
      </div>
    </li>
  );
}

/** The card, drawn from props only. */
export function TagsView({
  tags,
  busy,
  error,
  onRetry,
  handlers,
}: {
  tags: Tag[] | null;
  busy: boolean;
  error: string | null;
  onRetry: () => void;
  handlers: TagHandlers;
}) {
  return (
    <Card title="Tags" note="Each member can tag a record and make a tag. A rename changes it on each record and in each saved view.">
      {error && (
        <div className={STATE_ROW} role="alert">
          <span className="text-destructive">{error}</span>
          {tags === null && (
            <Button size="sm" variant="secondary" onClick={onRetry}>
              Retry
            </Button>
          )}
        </div>
      )}
      {tags === null ? (
        !error && (
          <p className={STATE_ROW} role="status">
            Loading…
          </p>
        )
      ) : tags.length === 0 ? (
        <p className="px-4 py-3 text-xs text-muted-foreground">No tags yet. Open a lead, a deal, a person or a company, and add one.</p>
      ) : (
        <ul className="divide-y divide-border/60">
          {tags.map((tag) => (
            <TagRow key={tag.id} tag={tag} busy={busy} handlers={handlers} />
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function TagsCard() {
  const read = useTags(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [going, setGoing] = useState<Tag | null>(null);

  const write = async (doing: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await doing();
      return true;
    } catch (exc) {
      setError(failureWords(exc, TRY_AGAIN));
      return false;
    } finally {
      setBusy(false);
      tg.tagsChanged();
      read.refresh();
    }
  };

  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <TagsView
        tags={read.tags}
        busy={busy}
        error={error ?? read.error}
        onRetry={read.refresh}
        handlers={{
          onRename: (tag, name) => write(() => tg.changeTag(tag.id, { name })),
          onColor: (tag, color) => void write(() => tg.changeTag(tag.id, { color })),
          // The count on screen can be old, so the question reads it now.
          onDelete: (tag) =>
            void write(async () => {
              const now = (await tg.countTags()).tags.find((t) => t.id === tag.id);
              if (now) setGoing(now);
            }),
        }}
      />
      <ConfirmDialog
        open={going !== null}
        title="Delete this tag?"
        subject={going?.name}
        body={going ? tg.deleteText(going) : ""}
        confirmLabel="Delete the tag"
        confirmVariant="destructive"
        onConfirm={() => {
          const tag = going;
          setGoing(null);
          if (tag) void write(() => tg.deleteTag(tag.id));
        }}
        onCancel={() => setGoing(null)}
      />
    </div>
  );
}
