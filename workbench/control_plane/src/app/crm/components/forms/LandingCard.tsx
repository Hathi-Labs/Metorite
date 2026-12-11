"use client";

/**
 * The Page card of the form editor (CRM-FORMS WF-4, slice LP-2, task 5900).
 *
 * Off, it is one quiet line and one button. On, it lists the parts of a landing
 * page in page order. A person moves a part up or down, edits it, or removes it
 * and may undo that. The form is a part too: it moves, and it never goes. "Add a
 * part" offers only the kinds that fit. The preview beside the card is the page of the
 * server, so this card draws no page of its own. The rules are in
 * `lib/forms/landing.ts`. It uses container queries only, for the narrow pane.
 */

import { useEffect, useId, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import {
  addable,
  addPart,
  ANSWER_MAX,
  firstPart,
  KIND_NAMES,
  KIND_NOTES,
  movePart,
  nameOf,
  NAME_MAX,
  nearLimit,
  partsOf,
  patchPart,
  POINT_MAX,
  POINT_TEXT_MAX,
  POINTS_MAX,
  POINTS_MIN,
  QUESTION_MAX,
  QUESTIONS_MAX,
  QUOTE_MAX,
  removePart,
  startLanding,
  TEXT_MAX,
  TITLE_MAX,
  type Part,
  type Undo,
  undoAfterPlain,
  undoAfterRemove,
  undoShown,
  type PartKind,
} from "../../lib/forms/landing";
import { getFormsApi } from "../../lib/forms/formsApi";
import type { Landing } from "../../lib/forms/types";
import { Card } from "../SettingsCards";
import PictureFields from "./PictureFields";

export const LANDING_OFF_LINE = "Make this a landing page";
export const LANDING_NOTE = "Put your words around the form. The preview shows each change.";
export const FULL_LINE = "The page has the most parts that it can hold.";
export const PLAIN_NOTE = "The parts go. Undo brings the whole page back.";

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const rowsOf = (v: unknown): Record<string, unknown>[] => (Array.isArray(v) ? (v as Record<string, unknown>[]) : []);
const label = "block text-xs font-medium text-foreground";

/** A text box that shows its count only when the limit is close. */
function Text({
  id,
  name,
  value,
  max,
  area = false,
  placeholder,
  onChange,
}: {
  id: string;
  name: string;
  value: string;
  max: number;
  area?: boolean;
  placeholder?: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className={label}>{name}</label>
      {area ? (
        <Textarea id={id} value={value} maxLength={max} rows={4} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <Input id={id} value={value} maxLength={max} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      )}
      {nearLimit(value.length, max) ? (
        <p className="text-xs text-muted-foreground" data-landing-count="">{value.length} of {max} letters</p>
      ) : null}
    </div>
  );
}

/** The boxes of one part. */
function PartFields({
  part,
  uid,
  first,
  onPatch,
  picture,
}: {
  part: Part;
  uid: string;
  /** The part is the first one of the page. */
  first: boolean;
  onPatch: (patch: Record<string, unknown>) => void;
  /** The rest of a picture part. */
  picture: Pick<React.ComponentProps<typeof PictureFields>, "file" | "onMade" | "onSay" | "onFirst">;
}) {
  const items = rowsOf(part.items);
  const setItem = (i: number, patch: Record<string, unknown>) => onPatch({ items: items.map((it, n) => (n === i ? { ...it, ...patch } : it)) });
  const dropItem = (i: number) => onPatch({ items: items.filter((_, n) => n !== i) });
  const itemBar = (i: number, min: number, what: string) =>
    items.length > min ? (
      <Button variant="ghost" size="sm" icon="Trash2" aria-label={`Remove ${what} ${i + 1}`} onClick={() => dropItem(i)}>
        Remove
      </Button>
    ) : null;
  switch (part.kind) {
    case "form":
      return <Text id={`${uid}-title`} name="Heading above the form (optional)" value={str(part.title)} max={TITLE_MAX} onChange={(title) => onPatch({ title })} />;
    case "points":
      return (
        <div className="space-y-3">
          <Text id={`${uid}-title`} name="Heading (optional)" value={str(part.title)} max={TITLE_MAX} onChange={(title) => onPatch({ title })} />
          {items.map((it, i) => (
            <div key={i} className="space-y-2 rounded-lg border border-border p-3">
              <Text id={`${uid}-p${i}t`} name={`Point ${i + 1}`} value={str(it.title)} max={POINT_MAX} onChange={(title) => setItem(i, { title })} />
              <Text id={`${uid}-p${i}x`} name="A line about it (optional)" value={str(it.text)} max={POINT_TEXT_MAX} onChange={(text) => setItem(i, { text })} />
              {itemBar(i, POINTS_MIN, "point")}
            </div>
          ))}
          {items.length < POINTS_MAX ? (
            <Button variant="secondary" size="sm" icon="Plus" onClick={() => onPatch({ items: [...items, { title: "", text: "" }] })}>
              Add a point
            </Button>
          ) : null}
        </div>
      );
    case "text":
      return (
        <div className="space-y-3">
          <Text id={`${uid}-title`} name="Heading (optional)" value={str(part.title)} max={TITLE_MAX} onChange={(title) => onPatch({ title })} />
          <Text id={`${uid}-text`} name="Text" area value={str(part.text)} max={TEXT_MAX} placeholder="A blank line starts a new paragraph." onChange={(text) => onPatch({ text })} />
        </div>
      );
    case "quote":
      return (
        <div className="space-y-3">
          <Text id={`${uid}-text`} name="What the customer says" area value={str(part.text)} max={QUOTE_MAX} onChange={(text) => onPatch({ text })} />
          <div className="grid gap-3 @md:grid-cols-2">
            <Text id={`${uid}-name`} name="Name" value={str(part.name)} max={NAME_MAX} onChange={(name) => onPatch({ name })} />
            <Text id={`${uid}-role`} name="Job or company (optional)" value={str(part.role)} max={NAME_MAX} onChange={(role) => onPatch({ role })} />
          </div>
        </div>
      );
    case "questions":
      return (
        <div className="space-y-3">
          <Text id={`${uid}-title`} name="Heading (optional)" value={str(part.title)} max={TITLE_MAX} onChange={(title) => onPatch({ title })} />
          {items.map((it, i) => (
            <div key={i} className="space-y-2 rounded-lg border border-border p-3">
              <Text id={`${uid}-q${i}q`} name={`Question ${i + 1}`} value={str(it.question)} max={QUESTION_MAX} onChange={(question) => setItem(i, { question })} />
              <Text id={`${uid}-q${i}a`} name="Answer" area value={str(it.answer)} max={ANSWER_MAX} onChange={(answer) => setItem(i, { answer })} />
              {itemBar(i, 1, "question")}
            </div>
          ))}
          {items.length < QUESTIONS_MAX ? (
            <Button variant="secondary" size="sm" icon="Plus" onClick={() => onPatch({ items: [...items, { question: "", answer: "" }] })}>
              Add a question
            </Button>
          ) : null}
        </div>
      );
    case "picture":
      return <PictureFields part={part} uid={uid} first={first} onPatch={onPatch} {...picture} />;
    default:
      return null;
  }
}

/** The file name of each picture of the page, by its id. A read that fails leaves the names out. */
function usePictureNames(ids: string[]) {
  const [names, setNames] = useState<Record<string, string | null>>({});
  const unknown = ids.filter((id) => !(id in names)).join(",");
  useEffect(() => {
    if (!unknown) return;
    let live = true;
    const asked = unknown.split(",");
    getFormsApi()
      .pictureNames(asked)
      // A picture that is gone has no name, so it is not asked again.
      .then(({ items }) => live && setNames((now) => ({ ...now, ...Object.fromEntries([...asked.map((id) => [id, null]), ...items.map((i) => [i.id, i.name])]) })))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [unknown]);
  return { names, learn: (id: string, name: string | null) => setNames((now) => ({ ...now, [id]: name })) };
}

/** The first words of a part, so a row says more than its name. A picture says its file too. */
export function glance(p: Part, file?: string | null): string {
  if (p.kind === "picture" && file) return [file, str(p.alt)].filter(Boolean).join(" \u00b7 ");
  const first = str(p.title) || str(p.text) || str(p.name) || str(p.alt) || str(rowsOf(p.items)[0]?.title) || str(rowsOf(p.items)[0]?.question);
  return first.length > 60 ? `${first.slice(0, 57)}...` : first;
}

let counter = 0;
const freshId = () => `p${(counter += 1)}`;

export default function LandingCard({
  landing,
  onChange,
  onLate,
  onSay,
  children,
}: {
  landing: Landing | null;
  onChange: (next: Landing | null) => void;
  /**
   * A picture arrived after this card changed or closed, so the editor places it in the page that it holds now.
   * `was` is the picture that the part had when the upload began.
   */
  onLate: (was: string, id: string) => void;
  /** Words for the member, beside the Save button. */
  onSay: (words: string) => void;
  /** The issues of this card. */
  children?: React.ReactNode;
}) {
  const uid = useId();
  const root = useRef<HTMLDivElement>(null);
  const parts = partsOf(landing);
  // A part keeps one id while it lives, so a row keeps its place and its focus when the list changes.
  const known = useRef<{ landing: Landing | null; ids: string[] }>({ landing: null, ids: [] });
  if (known.current.landing !== landing) {
    // A change that this card did not make (the chat, Discard, a save): new ids for each part.
    known.current = { landing, ids: parts.map(freshId) };
  }
  const ids = known.current.ids;
  const emit = (next: Landing | null, nextIds: string[]) => {
    known.current = { landing: next, ids: nextIds };
    onChange(next);
  };
  const { names, learn } = usePictureNames(parts.filter((p) => p.kind === "picture").map((p) => str(p.id)).filter(Boolean));
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  const [editing, setEditing] = useState<string | null>(null);
  const [undo, setUndo] = useState<Undo | null>(null);
  // Focus follows the part after a move, and goes to Undo after a remove.
  const [focus, setFocus] = useState<{ id: string; dir: "up" | "down" } | "undo" | null>(null);
  useEffect(() => {
    if (!focus) return;
    const el = root.current;
    if (focus === "undo") el?.querySelector<HTMLElement>("[data-landing-undo] button")?.focus();
    else {
      const row = el?.querySelector(`[data-part-id="${focus.id}"]`);
      const want = row?.querySelector<HTMLButtonElement>(`[data-move="${focus.dir}"]`);
      const other = row?.querySelector<HTMLButtonElement>(`[data-move="${focus.dir === "up" ? "down" : "up"}"]`);
      (want && !want.disabled ? want : other)?.focus();
    }
    setFocus(null);
  }, [focus]);
  // Undo shows only while the page is the one that the change made.
  const undoNow = undoShown(undo, landing);

  const back = () => {
    if (!undoNow) return;
    emit(undoNow.before, undoNow.beforeIds);
    setEditing(null);
    setUndo(null);
  };
  const undoLine = undoNow ? (
    <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground" role="status" data-landing-undo="">
      <span>{undoNow.what}</span>
      <Button variant="ghost" size="sm" onClick={back}>Undo</Button>
    </p>
  ) : null;

  if (!landing) {
    return (
      <Card title="Page" note="A page with your words around the form.">
        <div ref={root} className="space-y-2 p-4" data-forms-landing="off">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-0 text-sm text-muted-foreground">{LANDING_OFF_LINE}</p>
            <Button variant="secondary" size="sm" icon="Plus" onClick={() => { setEditing(null); setUndo(null); const next = startLanding(); emit(next, next.parts.map(freshId)); }}>
              Make a landing page
            </Button>
          </div>
          {undoLine}
        </div>
      </Card>
    );
  }

  const offer = addable(landing);
  const change = (next: Landing, nextIds: string[] = ids) => { setUndo(null); emit(next, nextIds); };
  const move = (i: number, by: -1 | 1) => {
    const nextIds = [...ids];
    [nextIds[i], nextIds[i + by]] = [nextIds[i + by], nextIds[i]];
    change(movePart(landing, i, by), nextIds);
    setFocus({ id: ids[i], dir: by === -1 ? "up" : "down" });
  };
  const remove = (i: number) => {
    const part = parts[i];
    if (part.kind === "form") return;
    const next = removePart(landing, i);
    setUndo(undoAfterRemove(undoNow, landing, ids, next, part));
    emit(next, ids.filter((_, n) => n !== i));
    setEditing(null);
    setFocus("undo");
  };
  const plain = () => {
    setEditing(null);
    setUndo(undoAfterPlain(landing, ids));
    emit(null, []);
    setFocus("undo");
  };
  // By the id and not by the place: a picture can land after the part moved or the words changed.
  const patchById = (id: string, patch: Record<string, unknown>): boolean => {
    const { landing: now, ids: nowIds } = known.current;
    const at = nowIds.indexOf(id);
    if (!here.current || !now || at < 0) return false;
    change(patchPart(now, at, patch), nowIds);
    return true;
  };
  // A save gives each row a new id, and another tab closes this card. The picture still lands.
  const land = (id: string, made: { id: string; name: string | null }, was: string) => {
    if (here.current) learn(made.id, made.name);
    if (!patchById(id, { id: made.id })) onLate(was, made.id);
  };
  const toFirst = (i: number) => {
    change(firstPart(landing, i), [ids[i], ...ids.filter((_, n) => n !== i)]);
    setFocus({ id: ids[i], dir: "down" });
  };
  const add = (kind: PartKind) => {
    const next = addPart(landing, kind);
    const id = freshId();
    change(next, [...ids, id]);
    setEditing(id);
  };
  return (
    <Card
      title="Page"
      note={LANDING_NOTE}
      action={
        <Button variant="ghost" size="sm" onClick={plain} title={PLAIN_NOTE}>
          Make it a plain form
        </Button>
      }
    >
      <div ref={root} className="space-y-3 p-4" data-forms-landing="on">
        <ol className="space-y-2" aria-label="The parts of the page, in order">
          {parts.map((p, i) => {
            const id = ids[i];
            const name = nameOf(p);
            const open = editing === id;
            const isForm = p.kind === "form";
            return (
              <li key={id} data-part-id={id} className="rounded-lg border border-border bg-card" data-landing-part={p.kind}>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2">
                  <div className="min-w-0 flex-1 basis-40">
                    <p className="text-sm font-medium text-foreground">{name}</p>
                    <p className="truncate text-xs text-muted-foreground">{glance(p, names[str(p.id)]) || KIND_NOTES[p.kind]}</p>
                  </div>
                  <div className="flex items-center gap-0.5">
                    <Button variant="ghost" size="icon-sm" icon="ArrowUp" data-move="up" aria-label={`Move ${name} up`} disabled={i === 0} onClick={() => move(i, -1)} />
                    <Button variant="ghost" size="icon-sm" icon="ArrowDown" data-move="down" aria-label={`Move ${name} down`} disabled={i === parts.length - 1} onClick={() => move(i, 1)} />
                    <Button variant="ghost" size="sm" icon="Pencil" aria-expanded={open} aria-label={`Edit ${name}`} onClick={() => setEditing(open ? null : id)}>
                      {open ? "Done" : "Edit"}
                    </Button>
                    {isForm ? null : <Button variant="ghost" size="icon-sm" icon="Trash2" aria-label={`Remove ${name}`} onClick={() => remove(i)} />}
                  </div>
                </div>
                {open ? (
                  <div className="border-t border-border p-3">
                    <PartFields
                      part={p}
                      uid={`${uid}-${id}`}
                      first={i === 0}
                      onPatch={(patch) => patchById(id, patch)}
                      picture={{ file: names[str(p.id)], onMade: (made, was) => land(id, made, was), onSay, onFirst: () => toFirst(i) }}
                    />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>

        {undoLine}

        {offer.length > 0 ? (
          <div className="space-y-1.5" role="group" aria-label="Add a part">
            <span className={label}>Add a part</span>
            {parts.length === 1 ? <p className="text-xs text-muted-foreground" data-landing-first="">Your page has only the form. Add a part to put your words around it.</p> : null}
            <div className="flex flex-wrap gap-2">
              {offer.map((k) => (
                <Button key={k} variant="secondary" size="sm" icon="Plus" title={KIND_NOTES[k]} onClick={() => add(k)}>
                  {KIND_NAMES[k]}
                </Button>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">{FULL_LINE}</p>
        )}
        {children}
      </div>
    </Card>
  );
}
