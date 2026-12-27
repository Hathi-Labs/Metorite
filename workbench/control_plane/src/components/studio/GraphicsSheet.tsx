"use client";

/**
 * The graphics of the app in the Studio IDE (STU-ART-4, task 6547).
 *
 * Interaction: the owner opens "Graphics" at the foot of the Files tree. A sheet lists each graphic of the draft
 * with its picture, its name and its kind, and three acts: Make again, Upload and Delete. A form below makes or
 * uploads a new one. **Each act that buys a picture asks first and says so** (the ART-4 done-when). Delete and a
 * replacing upload ask too, because nothing here undoes them. While a write runs, the sheet says what runs and each
 * button is off. A picture that the gateway still makes shows as pending until its stamp changes in the draft.
 *
 * It uses the shared `Modal`, `ConfirmDialog`, `Input`, `SelectButton` and `Button`. Fence: `GraphicsSheet.test.tsx`.
 */
import { useEffect, useRef, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { SelectButton } from "@/components/ui/SelectButton";
import {
  ART_FAILED, ART_KIND_LABELS, ART_KINDS, ART_NAME, ART_NAME_HINT, ART_PENDING, artUrl, deleteArt, graphicsOf,
  makeArt, uploadArt, type ArtKind, type ArtResult, type Graphic,
} from "@/lib/studio/artApi";

/** The words on the cost of a generate, the same in each place. */
export const ART_COST = "This uses one picture from your organization's AI credits.";
/** How long the sheet waits for a picture that is still on its way: longer than the gateway (750 s). */
export const ART_PENDING_LIMIT_MS = 15 * 60_000;

export type ArtAct =
  | { act: "make"; name: string; kind: ArtKind; subject: string }
  | { act: "upload"; name: string; kind: ArtKind; file: Blob }
  | { act: "delete"; name: string };

export interface ArtAsk {
  title: string;
  body: string;
  confirmLabel: string;
  icon: string;
  destructive: boolean;
}

/** The question before an act, or null when the act costs nothing and replaces nothing. */
export function artAsk(a: ArtAct, held: readonly Graphic[]): ArtAsk | null {
  const exists = held.some((g) => g.name === a.name);
  if (a.act === "make") {
    return {
      title: exists ? `Make "${a.name}" again?` : `Make "${a.name}"?`,
      body: !exists ? ART_COST : `${ART_COST} The new picture replaces the current one. ${a.subject.trim()
        ? "" : "It follows the name only. To say what to draw, type the name and the words in the form below. "}An earlier version in History keeps the old picture.`,
      confirmLabel: "Make picture", icon: "Sparkles", destructive: false,
    };
  }
  if (a.act === "delete") {
    return {
      title: `Delete "${a.name}"?`,
      body: "The app draws its fallback in place of this picture. A published version keeps its picture.",
      confirmLabel: "Delete", icon: "Trash2", destructive: true,
    };
  }
  return exists
    ? { title: `Replace "${a.name}"?`, body: "The image replaces the current picture. An earlier version in History keeps the old picture.",
        confirmLabel: "Replace", icon: "Upload", destructive: false }
    : null;
}

const BUSY_WORDS: Record<ArtAct["act"], string> = {
  make: "Making the picture…", upload: "Uploading the image…", delete: "Deleting the graphic…",
};

export interface GraphicsSheetProps {
  open: boolean;
  phone: boolean;
  onClose: () => void;
  pkg: string;
  manifest: unknown;
  /** A write landed: the page reads the draft again. */
  onChanged: () => void;
}

export default function GraphicsSheet({ open, phone, onClose, pkg, manifest, onChanged }: GraphicsSheetProps) {
  const held = graphicsOf(manifest);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<ArtKind>("illustration");
  const [subject, setSubject] = useState("");
  const [busy, setBusy] = useState<ArtAct | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [asking, setAsking] = useState<ArtAct | null>(null);
  // A picture that the BFF stopped waiting for: the name and its stamp of before.
  const [waiting, setWaiting] = useState<{ name: string; from: string | null } | null>(null);
  const stampOf = (n: string) => held.find((g) => g.name === n)?.stamp ?? null;
  const pending = waiting !== null && stampOf(waiting.name) === waiting.from;
  useEffect(() => {
    if (!pending) return undefined;
    const t = window.setTimeout(() => { setWaiting(null); setProblem(ART_FAILED); }, ART_PENDING_LIMIT_MS);
    return () => window.clearTimeout(t);
  }, [pending]);
  const picker = useRef<HTMLInputElement>(null);
  const picking = useRef<{ name: string; kind: ArtKind } | null>(null);
  // The page keeps one IDE across apps, and the caller keys this sheet by the app. A write that ends after the
  // member left the app must not touch the page, because `onChanged` reads the draft of the app of the write.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  const off = busy !== null || pending;
  const nameOk = ART_NAME.test(name);

  const run = async (a: ArtAct) => {
    const before = stampOf(a.name);
    setBusy(a);
    setProblem(null);
    setWaiting(null);
    const result: ArtResult = a.act === "make" ? await makeArt(pkg, a.name, a.kind, a.subject.trim())
      : a.act === "upload" ? await uploadArt(pkg, a.name, a.kind, a.file)
      : await deleteArt(pkg, a.name);
    if (!alive.current) return;
    setBusy(null);
    if (result.ok) {
      if (a.name === name) { setName(""); setSubject(""); }
      onChanged();
    } else if (result.pending) setWaiting({ name: a.name, from: before });
    else setProblem(result.message);
  };
  const start = (a: ArtAct) => {
    if (artAsk(a, held)) setAsking(a);
    else void run(a);
  };
  const pick = (n: string, k: ArtKind) => { picking.current = { name: n, kind: k }; picker.current?.click(); };
  const ask = asking ? artAsk(asking, held) : null;

  return (
    <>
      <Modal open={open} onClose={onClose} title="Graphics" icon="Image" size="md" placement={phone ? "sheet" : "end"}
        closeLabel="Close the graphics">
        <div className="max-h-[70vh] space-y-3 overflow-y-auto p-4" data-graphics-sheet>
          <p className="text-xs text-muted-foreground">
            Pictures that the screens of this app can draw. Each picture that you make uses one picture of your
            organization&apos;s AI credits.
          </p>
          {held.length === 0 ? <EmptyState icon="Image" message="No graphics yet" hint="Make one below, or ask Mira." /> : (
            <ul className="space-y-2">
              {held.map((g) => (
                <li key={g.name} data-graphic={g.name} className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card p-2">
                  {/* eslint-disable-next-line @next/next/no-img-element -- the bytes come from the signed BFF route */}
                  <img src={artUrl(pkg, g)} alt="" className="h-12 w-12 shrink-0 rounded-md bg-secondary object-contain" />
                  <div className="min-w-28 flex-1">
                    <p className="break-all text-xs font-medium text-foreground">{g.name}</p>
                    <p className="text-[11px] text-muted-foreground">{ART_KIND_LABELS[g.kind]}</p>
                  </div>
                  <div className="ml-auto flex items-center gap-1">
                    <Button variant="secondary" size="sm" icon="Sparkles" disabled={off}
                      onClick={() => start({ act: "make", name: g.name, kind: g.kind, subject: "" })}>Make again</Button>
                    <Button variant="ghost" size="icon-sm" icon="Upload" disabled={off} aria-label={`Upload an image for ${g.name}`}
                      title="Upload an image" onClick={() => pick(g.name, g.kind)} />
                    <Button variant="ghost" size="icon-sm" icon="Trash2" disabled={off} aria-label={`Delete ${g.name}`}
                      title="Delete" onClick={() => start({ act: "delete", name: g.name })} />
                  </div>
                </li>
              ))}
            </ul>
          )}
          <div className="space-y-2 border-t border-border pt-3" data-new-graphic>
            <p className="text-xs font-medium text-foreground">New graphic</p>
            <div className="flex flex-wrap items-center gap-2">
              <Input inputSize="md" className="min-w-0 flex-1" aria-label="Name of the graphic" placeholder="Name, such as hero"
                value={name} maxLength={40} onChange={(e) => setName(e.target.value.toLowerCase())} />
              <SelectButton label="Kind" value={kind} widthClass="w-32"
                options={ART_KINDS.map((k) => ({ value: k, label: ART_KIND_LABELS[k] }))}
                onChange={(v) => setKind(ART_KINDS.find((k) => k === v) ?? "illustration")} />
            </div>
            {name && !nameOk ? <p className="text-[11px] text-destructive">{ART_NAME_HINT}</p> : null}
            <Input inputSize="md" aria-label="What to draw" placeholder="What to draw (optional)" value={subject}
              maxLength={300} onChange={(e) => setSubject(e.target.value)} />
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" icon="Sparkles" disabled={off || !nameOk}
                onClick={() => start({ act: "make", name, kind, subject })}>Make picture</Button>
              <Button variant="secondary" size="sm" icon="Upload" disabled={off || !nameOk}
                onClick={() => pick(name, kind)}>Upload image</Button>
            </div>
          </div>
          {busy || pending ? (
            <p role="status" className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Icon name="Loader2" size={12} className="animate-spin" />
              {busy ? BUSY_WORDS[busy.act] : ART_PENDING}
            </p>
          ) : null}
          {problem ? <p role="alert" className="text-xs text-destructive">{problem}</p> : null}
          <input ref={picker} type="file" className="hidden" accept="image/png,image/jpeg,image/webp" tabIndex={-1}
            aria-label="Image file of the graphic"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file && picking.current) start({ act: "upload", ...picking.current, file });
            }} />
        </div>
      </Modal>
      {asking && ask ? (
        <ConfirmDialog open title={ask.title} body={ask.body} confirmLabel={ask.confirmLabel} icon={ask.icon}
          confirmVariant={ask.destructive ? "destructive" : "primary"}
          onConfirm={() => { const a = asking; setAsking(null); void run(a); }}
          onCancel={() => setAsking(null)} />
      ) : null}
    </>
  );
}
