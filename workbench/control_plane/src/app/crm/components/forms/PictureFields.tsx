"use client";

/**
 * The boxes of a picture on a landing page (CRM-FORMS WF-4, slice LP-3, task 5900).
 *
 * A member chooses a file or drops one here. The server makes the picture that
 * the page shows, so it appears in the preview and not in this card. The words
 * for a person who cannot see it are required.
 */

import { useEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { getFormsApi } from "../../lib/forms/formsApi";
import { formsErrorMessage } from "../../lib/forms/formsErrors";
import { ALT_MAX, CAPTION_MAX, pictureIssue } from "../../lib/forms/landing";

export const PICTURE_HINT = "or drop one here. A PNG or a JPEG, 5 MB at most.";
export const pictureOn = (file: string | null | undefined): string => `${file ? file : "The picture"} is on the page. See it in the preview.`;
export const PICTURE_BUSY = "Adding the picture…";
export const ALT_NAME = "What it shows, for people who cannot see it";
export const ALT_NEEDED = "Write this before you save.";
export const BESIDE = "It shows beside the headline.";
export const BESIDE_BUTTON = "Put it beside the headline";

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const label = "block text-xs font-medium text-foreground";

/** The file as base64, with no `data:` in front. */
function base64Of(file: File): Promise<string> {
  return new Promise((ok, no) => {
    const reader = new FileReader();
    reader.onload = () => ok(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => no(new Error("That file could not be opened."));
    reader.readAsDataURL(file);
  });
}

/** The box that takes a picture file, by its button or by a drop. */
export function PictureDrop({
  id,
  file,
  on = pictureOn,
  onMade,
  onSay,
}: {
  /** The picture that it holds, "" for none. */
  id: string;
  /** The name of the file, when it is known. */
  file?: string | null;
  /** The words for a picture that it holds. */
  on?: (file: string | null | undefined) => string;
  /** A picture arrived. `was` is the picture when its upload began. */
  onMade: (made: { id: string; name: string | null }, was: string) => void;
  /** Words for the member when this box is gone before the answer came. */
  onSay: (words: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const has = id !== "";
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  const take = async (chosen: File | undefined) => {
    if (!chosen || busy) return;
    const issue = pictureIssue(chosen);
    setError(issue);
    if (issue) return;
    setBusy(true);
    const was = id;
    try {
      onMade(await getFormsApi().picture(await base64Of(chosen), chosen.name), was);
    } catch (e) {
      const words = formsErrorMessage(e, "The picture was not added. Check your connection, then try again.");
      // A save, another tab or the chat can close these boxes while the file goes up.
      if (here.current) setError(words);
      else onSay(words);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className={`flex min-h-20 flex-col items-start justify-center gap-2 rounded-lg border border-dashed p-3 ${over ? "border-primary bg-primary/5" : "border-border"}`}
      data-picture-drop=""
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        void take(e.dataTransfer.files[0]);
      }}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Button variant="secondary" size="sm" icon="Image" disabled={busy} onClick={() => input.current?.click()}>
          {has ? "Choose another picture" : "Choose a picture"}
        </Button>
        <span className="min-w-0 text-xs text-muted-foreground [overflow-wrap:anywhere]" role="status">{busy ? PICTURE_BUSY : has ? on(file) : PICTURE_HINT}</span>
      </div>
      <Input
        ref={input}
        type="file"
        accept="image/png,image/jpeg"
        className="hidden"
        aria-label="Choose a picture"
        onChange={(e) => {
          const chosen = e.target.files?.[0];
          // The same file twice in a row is a change too.
          e.target.value = "";
          void take(chosen);
        }}
      />
      {error ? <p className="text-xs text-destructive" role="alert">{error}</p> : null}
    </div>
  );
}

export default function PictureFields({
  part,
  uid,
  first,
  file,
  onPatch,
  onMade,
  onSay,
  onFirst,
}: {
  part: Record<string, unknown>;
  uid: string;
  /** The picture is the first part, so it shows beside the headline. */
  first: boolean;
  /** The name of the file, when it is known. */
  file?: string | null;
  onPatch: (patch: Record<string, unknown>) => void;
  /** A picture arrived. `was` is the picture of this part when its upload began. */
  onMade: (made: { id: string; name: string | null }, was: string) => void;
  /** Words for the member when these boxes are gone before the answer came. */
  onSay: (words: string) => void;
  onFirst: () => void;
}) {
  const has = str(part.id) !== "";

  return (
    <div className="space-y-3">
      <PictureDrop id={str(part.id)} file={file} onMade={onMade} onSay={onSay} />
      <div className="space-y-1">
        <label htmlFor={`${uid}-alt`} className={label}>{ALT_NAME}</label>
        <Input id={`${uid}-alt`} value={str(part.alt)} maxLength={ALT_MAX} placeholder="The new printer in a workshop" onChange={(e) => onPatch({ alt: e.target.value })} />
        {has && !str(part.alt).trim() ? <p className="text-xs text-muted-foreground">{ALT_NEEDED}</p> : null}
      </div>
      <div className="space-y-1">
        <label htmlFor={`${uid}-caption`} className={label}>Line under it (optional)</label>
        <Input id={`${uid}-caption`} value={str(part.caption)} maxLength={CAPTION_MAX} onChange={(e) => onPatch({ caption: e.target.value })} />
      </div>
      {first ? (
        <p className="text-xs text-muted-foreground" data-picture-first="">{BESIDE}</p>
      ) : (
        <Button variant="ghost" size="sm" icon="ArrowUp" onClick={onFirst}>{BESIDE_BUTTON}</Button>
      )}
    </div>
  );
}
