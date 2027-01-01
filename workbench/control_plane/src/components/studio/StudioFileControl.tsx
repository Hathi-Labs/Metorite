"use client";

/**
 * The control of a `file` field in a form (task 6781). It shows each file by its name, or by a small picture of an
 * image that the member just added, and never by its id. "Choose a file" sends the file at once, and the draft gets
 * the id of the answer. The save of the form then names it (`lib/studio/formFile.ts`).
 *
 * `StudioForm` gives the object and the door in `FormFiles`. A form with no such value keeps its plain box: the
 * write form of a workflow, whose value can be a token, and the form of a logic action, which names no object.
 *
 * The kit of a custom screen holds this file too, so it imports no route and no fetch.
 */
import { createContext, useContext, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { useFormUploads } from "@/components/studio/formPicker";
import { type Draft, type RelationNames, labelOf } from "@/lib/studio/blocks";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import {
  FILE_TYPES_LINE, FORM_FILE_ACCEPT, NO_FILE_LINE, SAMPLE_FILE_LINE, fileFault, fileWay, fileWords, sendFiles,
} from "@/lib/studio/formFile";
import { draftIds, idsDraft } from "@/lib/studio/relationDraft";

export interface FormFilesValue {
  door: StudioDataDoor;
  object: string;
  /** The keys of the fields with a file on its way. A save waits for them. */
  pending: Set<string>;
  /** A save is on its way. A file that the member adds now would be lost, so the control waits. */
  saving: boolean;
}

/** What a file field needs to take a file. `StudioForm` gives it. */
export const FormFiles = createContext<FormFilesValue | null>(null);

export interface StudioFileControlProps {
  field: FieldSpec;
  draft: Draft;
  id: string;
  errorId?: string;
  files: FormFilesValue;
  /** The names of the stored files, from the read of the record. */
  stored?: RelationNames;
  onChange: (d: Draft) => void;
}

export default function StudioFileControl({ field, draft, id, errorId, files, stored, onChange }: StudioFileControlProps) {
  const { door, object, pending, saving } = files;
  const way = fileWay(door, useFormUploads());
  const input = useRef<HTMLInputElement | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [faults, setFaults] = useState<string[]>([]);
  const ids = draftIds(String(draft ?? ""));
  // The newest draft and handler: a file can arrive after the member removed another one.
  const live = useRef({ ids, onChange });
  useEffect(() => { live.current = { ids, onChange }; });
  const mounted = useRef(true);
  const made = useRef<string[]>([]);
  useEffect(() => {
    mounted.current = true;
    const urls = made.current;
    return () => {
      mounted.current = false;
      pending.delete(field.key);
      for (const url of urls.splice(0)) URL.revokeObjectURL(url);
    };
  }, [pending, field.key]);

  const set = (next: string[]) => {
    live.current.ids = next;
    live.current.onChange(idsDraft(next));
  };
  const arrived = (file: { id: string; name: string }, picture: Blob | null) => {
    if (!mounted.current) return;
    setNames((n) => ({ ...n, [file.id]: file.name }));
    // PNG and JPEG only: an SVG that a member opens from a blob address runs its script (task 7268).
    if (picture && /^image\/(?:png|jpeg)$/.test(picture.type) && typeof URL.createObjectURL === "function") {
      const url = URL.createObjectURL(picture);
      made.current.push(url);
      setThumbs((t) => ({ ...t, [file.id]: url }));
    }
    set(field.many ? [...live.current.ids, file.id] : [file.id]);
  };
  const during = async (work: () => Promise<string[]>) => {
    pending.add(field.key);
    setBusy(true);
    setFaults([]);
    let said: string[];
    try {
      said = await work();
    } catch (err) {
      said = [fileFault(err)];
    }
    pending.delete(field.key);
    if (!mounted.current) return;
    setBusy(false);
    setFaults(said);
  };
  const choose = () => {
    if (busy || saving) return;
    if (way === "upload") {
      input.current?.click();
      return;
    }
    // The frame: the parent opens its picker and sends the file. The call comes first, so the click still counts.
    void during(async () => {
      const got = await door.pickFile?.({ object, field: field.key, accept: FORM_FILE_ACCEPT });
      if (got?.id) arrived({ id: got.id, name: got.name }, got.preview ? new Blob([got.preview], { type: "image/jpeg" }) : null);
      return [];
    });
  };
  const take = (list: FileList | null) => {
    const picked = Array.from(list ?? []);
    if (picked.length === 0) return;
    void during(async () => (await sendFiles(door, object, field.key, picked, arrived)).faults);
  };

  const label = labelOf(field);
  const words = field.many ? (ids.length ? "Add files" : "Choose files") : ids.length ? "Replace" : "Choose a file";
  return (
    <div className="space-y-1.5" data-file-control="">
      {ids.length > 0 ? (
        <ul aria-label={`Files of ${label}`} className="space-y-1">
          {ids.map((fid, i) => {
            const name = fileWords(ids, i, { ...stored, ...names });
            return (
              <li key={fid} className="flex min-w-0 items-center gap-2 rounded-md bg-muted px-2 py-1.5">
                {thumbs[fid] ? (
                  <img src={thumbs[fid]} alt="" className="h-8 w-8 shrink-0 rounded border border-border object-cover" />
                ) : <Icon name="Paperclip" size={14} className="shrink-0 text-muted-foreground" />}
                <span className="min-w-0 flex-1 break-words text-xs text-foreground">{name}</span>
                <Button type="button" variant="ghost" size="icon-xs" icon="X" disabled={saving} aria-label={`Remove ${name} from ${label}`}
                  onClick={() => {
                    set(live.current.ids.filter((x) => x !== fid));
                    document.getElementById(id)?.focus();
                  }} />
              </li>
            );
          })}
        </ul>
      ) : null}
      {way ? (
        <Button id={id} type="button" variant="secondary" size="md" icon="Paperclip" loading={busy} disabled={saving}
          aria-label={`${words}, ${label}`} aria-describedby={errorId} onClick={choose}>
          {words}
        </Button>
      ) : (
        <p id={id} tabIndex={-1} className="text-xs text-muted-foreground">{door.sample ? SAMPLE_FILE_LINE : NO_FILE_LINE}</p>
      )}
      {way && !errorId ? <p className="text-xs text-muted-foreground">{FILE_TYPES_LINE}</p> : null}
      {way === "upload" ? (
        <input ref={input} type="file" className="hidden" tabIndex={-1} aria-hidden="true" accept={FORM_FILE_ACCEPT}
          multiple={field.many === true} onChange={(e) => { take(e.target.files); e.target.value = ""; }} />
      ) : null}
      {faults.length > 0 ? (
        <ul role="alert" className="space-y-0.5 text-xs text-destructive">{faults.map((f, i) => <li key={i}>{f}</li>)}</ul>
      ) : null}
    </div>
  );
}

/** The file control of a field, or null when this form gives no `FormFiles`. */
export function useFormFiles(): FormFilesValue | null {
  return useContext(FormFiles);
}
