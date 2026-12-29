"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import CollapsibleSection from "@/components/ui/Collapsible";
import Input, { Textarea } from "@/components/ui/Input";
import { failureWords } from "@/lib/failureWords";

import { previewSignature, uploadSignatureImage } from "../lib/api";
import {
  CAPS, LAYOUTS, MAX_LINKS, canLink, cleanFields, customReply, galleryFields, layoutName, previewDocument,
  shownAccent, shows,
  type PreviewLook, type ReplyMode, type SignatureFields, type SignatureLayout,
  type SignatureTextField,
} from "../lib/signatureForm";
import { isDarkLogo, onWhite } from "../lib/signatureImages";
import { UPLOAD_OFF } from "../lib/signatureSave";

/**
 * The parts of the signature window (WS-17 SG-3b): the gallery of the five
 * layouts, the fields, the live preview and the reply choice.
 * `SignatureSetup.tsx` holds the states and the saves. The server draws each
 * signature here (D-EM-65), so no part of this file builds signature HTML.
 */

const LABEL = "block text-xs font-medium text-foreground";
const HINT = "text-xs text-muted-foreground";

// ── The preview ─────────────────────────────────────────────────────────────

type Drawn = { html: string | null; error: string | null; again: () => void };

/** Draw one layout on the server, 250 ms after the last change. The answer to
 *  the newest request wins, and the last picture stays until it comes. With no
 *  layout it asks for nothing. */
export function useSignaturePreview(layout: SignatureLayout | null, fields: SignatureFields): Drawn {
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  const first = useRef(true);
  const sent = JSON.stringify(cleanFields(fields));
  useEffect(() => {
    if (!layout) return;
    let live = true;
    const timer = setTimeout(() => {
      first.current = false;
      previewSignature(layout, JSON.parse(sent) as SignatureFields).then(
        (r) => { if (live) { setHtml(r.html); setError(null); } },
        (e) => { if (live) setError(failureWords(e, "The preview did not load. Try again.")); },
      );
    }, first.current ? 0 : 250);
    return () => { live = false; clearTimeout(timer); };
  }, [layout, sent, round]);
  return { html, error, again: () => setRound((n) => n + 1) };
}

/** The frame of one preview. The sandbox gives no script, no form and no link.
 *  `allow-same-origin` lets the page measure the height, as the reading pane
 *  does, and it runs nothing without `allow-scripts`. */
function Frame({ html, look, title, floor }: {
  html: string; look: PreviewLook; title: string; floor: number;
}) {
  const ref = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(floor);
  const measure = useCallback(() => {
    const body = ref.current?.contentDocument?.body;
    if (body) setHeight(Math.max(floor, Math.ceil(body.getBoundingClientRect().height)));
  }, [floor]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    return () => watch.disconnect();
  }, [measure]);
  return (
    <iframe
      ref={ref}
      title={title}
      srcDoc={previewDocument(html, look)}
      sandbox="allow-same-origin"
      referrerPolicy="no-referrer"
      tabIndex={-1}
      onLoad={measure}
      className="pointer-events-none block w-full border-0"
      style={{ height }}
    />
  );
}

const LOOKS: { id: PreviewLook; label: string }[] = [
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "phone", label: "Phone width" },
];

/** The preview of the form and of the saved signature. */
export function PreviewPanel({ drawn }: { drawn: Drawn }) {
  const [look, setLook] = useState<PreviewLook>("light");
  const { html, error, again } = drawn;
  return (
    <section aria-label="Preview" className="space-y-2" data-signature-preview={look}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={LABEL}>Preview</span>
        <Tabs tabs={LOOKS} activeTab={look} chrome="inline"
          onTabChange={(id) => setLook(id as PreviewLook)} />
      </div>
      <div className="overflow-hidden rounded-lg border border-border bg-secondary/40">
        <div className={look === "phone" ? "mx-auto w-full max-w-xs border-x border-border" : ""}>
          {html ? (
            <Frame html={html} look={look} title="Your signature" floor={140} />
          ) : (
            <p className={`${HINT} px-4 py-14 text-center`}>
              {html === null ? (error ? "No preview yet." : "Drawing your signature…")
                : "Add your name to see your signature."}
            </p>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
          {error}
          <Button variant="secondary" size="sm" onClick={again}>Try again</Button>
        </p>
      )}
    </section>
  );
}

// ── The gallery ─────────────────────────────────────────────────────────────

function LayoutCard({ id, name, note, fields, picked, onPick }: {
  id: SignatureLayout; name: string; note: string; fields: SignatureFields;
  picked: boolean; onPick: (id: SignatureLayout) => void;
}) {
  const { html, error } = useSignaturePreview(id, galleryFields(id, fields));
  return (
    <li className={`relative rounded-xl border bg-card ${picked ? "border-primary" : "border-border"} ${id === "compact" ? "sm:col-span-2" : ""}`}>
      {/* The button fills the card, under the words and the frame. They take no
          pointer, so each click of the card reaches it. */}
      <div className="absolute inset-0">
        <Button
          variant="ghost" size="none" radius="keep" layout="block"
          className="h-full w-full rounded-xl" aria-label={`${name}. ${note}`}
          aria-current={picked || undefined}
          onClick={() => onPick(id)} data-signature-layout={id}
        />
      </div>
      <div className="pointer-events-none relative flex h-full flex-col gap-2 p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-sm font-medium text-foreground">{name}</p>
            <p className={HINT}>{note}</p>
          </div>
          {picked && (
            <span className="flex shrink-0 items-center gap-1 text-xs text-primary">
              <Icon name="Check" size={14} /> Chosen
            </span>
          )}
        </div>
        <div className="overflow-hidden rounded-lg border border-border">
          {html ? (
            <Frame html={html} look="light" title={`${name}, with your details`} floor={64} />
          ) : (
            <p className={`${HINT} px-3 py-6 text-center`}>
              {error ? "The picture did not load. You can still choose this layout."
                : html === null ? "Drawing…" : "Add your name in the next step to see it."}
            </p>
          )}
        </div>
      </div>
    </li>
  );
}

export function LayoutGallery({ fields, picked, onPick }: {
  fields: SignatureFields; picked: SignatureLayout | null; onPick: (id: SignatureLayout) => void;
}) {
  return (
    <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-signature-gallery>
      {LAYOUTS.map((l) => (
        <LayoutCard key={l.id} {...l} fields={fields} picked={picked === l.id} onPick={onPick} />
      ))}
    </ul>
  );
}

// ── The reply choice ────────────────────────────────────────────────────────

const REPLY: { id: ReplyMode; label: string; note: string }[] = [
  { id: "short", label: "Short", note: "Your name, title, company and phone, on one line." },
  { id: "full", label: "Full", note: "The same signature as a new mail." },
  { id: "none", label: "None", note: "No signature on replies and forwards." },
];

/** What a reply and a forward carry (D-EM-71). A signature that the member
 *  wrote has no short form, so `custom` offers two choices. */
export function ReplyChoice({ value, onChange, custom = false }: {
  value: ReplyMode; onChange: (next: ReplyMode) => void; custom?: boolean;
}) {
  const id = useId();
  const shown = custom ? customReply(value) : value;
  const choices = custom ? REPLY.filter((r) => r.id !== "short") : REPLY;
  return (
    <div className="space-y-1.5" data-signature-reply={shown}>
      <span id={id} className={LABEL}>Replies and forwards</span>
      <div role="radiogroup" aria-labelledby={id} className="flex flex-wrap gap-2">
        {choices.map((c) => (
          <Button key={c.id} variant="secondary" size="sm" role="radio"
            aria-checked={shown === c.id} selected={shown === c.id}
            onClick={() => onChange(c.id)}>
            {c.label}
          </Button>
        ))}
      </div>
      <p className={HINT}>{choices.find((c) => c.id === shown)?.note}</p>
    </div>
  );
}

// ── The fields ──────────────────────────────────────────────────────────────

type Change = (patch: SignatureFields) => void;

function TextRow({ field, label, fields, onChange, hint, error, action, ...input }: {
  field: SignatureTextField; label: string; fields: SignatureFields; onChange: Change;
  hint?: string; error?: string | null; action?: React.ReactNode;
} & Pick<React.InputHTMLAttributes<HTMLInputElement>, "type" | "autoComplete" | "placeholder" | "required">) {
  const id = useId();
  const words = error || hint;
  return (
    <div className="space-y-1">
      <label htmlFor={id} className={LABEL}>{label}</label>
      <Input
        {...input}
        id={id}
        value={fields[field] ?? ""}
        maxLength={CAPS[field]}
        className="w-full"
        data-signature-field={field}
        aria-invalid={error ? true : undefined}
        aria-describedby={words ? `${id}-words` : undefined}
        onChange={(e) => onChange({ [field]: e.target.value })}
      />
      {words && (
        <p id={`${id}-words`} role={error ? "alert" : undefined}
          className={error ? "text-xs text-destructive" : HINT}>
          {words}
        </p>
      )}
      {action}
    </div>
  );
}

export type PictureKind = "logo" | "photo";
export interface PictureUploads {
  busy: boolean;
  of: (kind: PictureKind) => PictureState;
  start: (kind: PictureKind, file: File) => Promise<void>;
  /** "Add a white background": the member's own file again, on white. */
  whiten: (kind: PictureKind) => Promise<void>;
  /** Drop the error of an upload that ended: of one picture, or of both. */
  clearErrors: (only?: PictureKind) => void;
}
interface PictureState {
  busy: boolean;
  error: string | null;
  /** The file of a dark logo, and the address that it got. The warning shows
   *  only while the form still holds that address. */
  dark?: { url: string; file: File };
}

/** The uploads with no row on screen. The window says there that one runs, so
 *  Save waits, and it shows the error of one that failed. */
export function hiddenUploads(
  uploads: Pick<PictureUploads, "of">, shown: SignatureLayout | null,
): { busy: boolean; errors: { kind: PictureKind; words: string }[] } {
  const hidden = (["logo", "photo"] as const).filter((k) => !(shown && shows(shown, k)));
  return {
    busy: hidden.some((kind) => uploads.of(kind).busy),
    errors: hidden.flatMap((kind) => {
      const { error } = uploads.of(kind);
      return error ? [{ kind, words: `Your ${kind} did not upload. ${error}` }] : [];
    }),
  };
}

/** The uploads of the window. The state lives above the form, so a change of
 *  the layout loses neither the picture nor its error. The server hosts the
 *  picture (SG-1), and a refusal shows its sentence, which names the next step. */
export function usePictureUploads(accountId: string, onChange: Change): PictureUploads {
  const [state, setState] = useState<Partial<Record<PictureKind, PictureState>>>({});
  const put = (kind: PictureKind, next: PictureState) =>
    setState((s) => ({ ...s, [kind]: { dark: s[kind]?.dark, ...next } }));
  const send = async (kind: PictureKind, make: () => Promise<File>) => {
    put(kind, { busy: true, error: null });
    try {
      const file = await make();
      const image = await uploadSignatureImage(accountId, file, kind);
      const { url, width, height } = image;
      onChange({ [kind]: { url, width, height } });
      // The row that the picture goes to decides, and not `image.kind`. The
      // server answers the same bytes with the kind of their first upload.
      put(kind, { busy: false, error: null, dark: isDarkLogo({ ...image, kind }) ? { url, file } : undefined });
    } catch (e) {
      put(kind, {
        busy: false,
        error: failureWords(e, "That picture did not upload. Try again, or use a PNG or a JPEG."),
      });
    }
  };
  return {
    busy: Object.values(state).some((s) => s.busy),
    of: (kind) => state[kind] ?? { busy: false, error: null },
    start: (kind, file) => send(kind, async () => file),
    whiten: async (kind) => {
      const dark = state[kind]?.dark;
      if (dark) await send(kind, () => onWhite(dark.file));
    },
    clearErrors: (only) => setState((s) => Object.fromEntries(
      Object.entries(s).map(([kind, u]) => [kind, only && only !== kind ? u : { ...u, error: null }]))),
  };
}

/** The logo or the photo. */
function PictureRow({ kind, fields, onChange, uploads, available }: {
  kind: PictureKind; fields: SignatureFields; onChange: Change;
  uploads: PictureUploads; available: boolean;
}) {
  const file = useRef<HTMLInputElement>(null);
  const { busy, error, dark } = uploads.of(kind);
  const warn = !!dark && fields[kind]?.url === dark.url;
  const label = kind === "logo" ? "Logo" : "Photo";
  return (
    <div className="space-y-1.5" data-signature-picture={kind}>
      <span className={LABEL}>{label}</span>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="sm" icon="Upload" loading={busy} disabled={!available}
          onClick={() => file.current?.click()}>
          {busy ? "Uploading…" : fields[kind] ? `Change the ${kind}` : `Add a ${kind}`}
        </Button>
        {fields[kind] && (
          <Button variant="ghost" size="sm" icon="X" disabled={busy}
            onClick={() => { uploads.clearErrors(kind); onChange({ [kind]: null }); }}>
            Remove
          </Button>
        )}
      </div>
      <input ref={file} type="file" accept="image/png,image/jpeg,image/gif" className="hidden"
        aria-label={`Upload a ${kind}`}
        onChange={(e) => {
          const picked = e.target.files?.[0];
          if (picked) void uploads.start(kind, picked);
          e.target.value = "";
        }} />
      {warn && (
        <div role="status" data-signature-dark-logo
          className="space-y-2 rounded-lg border border-border bg-secondary/40 px-3 py-2">
          <p className="flex items-start gap-2 text-xs text-foreground">
            <Icon name="AlertTriangle" size={14} className="mt-0.5 shrink-0 text-warning" />
            <span>Your logo is dark and its background is clear. It can disappear in a dark mail app. Press Dark in the preview to see it.</span>
          </p>
          <Button variant="secondary" size="sm" icon="Image" disabled={busy}
            onClick={() => void uploads.whiten(kind)}>
            Add a white background
          </Button>
        </div>
      )}
      {error ? (
        <p role="alert" className="text-xs text-destructive">{error}</p>
      ) : (
        <p className={HINT}>
          {!available ? UPLOAD_OFF : "A PNG or a JPEG. Everybody who gets your mail sees it."}
        </p>
      )}
    </div>
  );
}

const BAD_LINK = "This does not open as a link. Type an address that starts with https://.";

function LinkRows({ fields, onChange }: { fields: SignatureFields; onChange: Change }) {
  const links = fields.links ?? [];
  const put = (i: number, patch: Partial<{ label: string; url: string }>) =>
    onChange({ links: links.map((l, n) => (n === i ? { ...l, ...patch } : l)) });
  return (
    <div className="space-y-2">
      <span className={LABEL}>Links</span>
      {links.map((l, i) => (
        <div key={i} className="space-y-1">
          <div className="flex items-center gap-2">
            <Input aria-label={`Name of link ${i + 1}`} value={l.label} maxLength={40}
              placeholder="LinkedIn" className="w-28 shrink-0"
              onChange={(e) => put(i, { label: e.target.value })} />
            <Input aria-label={`Address of link ${i + 1}`} value={l.url} maxLength={300}
              placeholder="https://" className="min-w-0 flex-1" inputMode="url"
              onChange={(e) => put(i, { url: e.target.value })} />
            <Button variant="ghost" size="icon-sm" icon="X" aria-label={`Remove link ${i + 1}`}
              onClick={() => onChange({ links: links.filter((_, n) => n !== i) })} />
          </div>
          {l.url.trim() && !canLink(l.url) && <p className="text-xs text-destructive">{BAD_LINK}</p>}
        </div>
      ))}
      {links.length < MAX_LINKS && (
        <Button variant="secondary" size="sm" icon="Plus"
          onClick={() => onChange({ links: [...links, { label: "", url: "" }] })}>
          Add a link
        </Button>
      )}
    </div>
  );
}

/** The fields that the layout draws. The three that a member always wants come
 *  first, and the rest folds under "More details". */
export function SignatureFieldsForm({
  layout, fields, onChange, phone, mailbox, uploads, uploadAvailable, nameError, html,
}: {
  layout: SignatureLayout;
  fields: SignatureFields;
  onChange: Change;
  /** The phone of the member's profile, or "" (SG-Q3). */
  phone: string;
  mailbox: string;
  uploads: PictureUploads;
  uploadAvailable: boolean;
  nameError: string | null;
  /** The last preview, which holds the colour that the server picked. */
  html: string | null;
}) {
  const id = useId();
  const row = { fields, onChange };
  const colour = fields.accent ?? shownAccent(html ?? "");
  const website = fields.website?.trim() ?? "";
  const picture = shows(layout, "logo") ? "logo" : shows(layout, "photo") ? "photo" : null;
  const more = LAYOUTS.some((l) => l.id === layout && l.id !== "compact");
  return (
    <div className="space-y-4" data-signature-fields={layout}>
      <TextRow {...row} field="name" label="Name" required autoComplete="name" error={nameError} />
      <TextRow {...row} field="title" label="Job title" autoComplete="organization-title" />
      <TextRow {...row} field="company" label="Company" autoComplete="organization" />
      <div className={shows(layout, "mobile") ? "grid grid-cols-1 gap-4 sm:grid-cols-2" : ""}>
        <TextRow {...row} field="phone" label="Phone" type="tel" autoComplete="off"
          action={phone && fields.phone?.trim() !== phone ? (
            <Button variant="secondary" size="sm" icon="Phone" className="mt-1"
              onClick={() => onChange({ phone })}>
              Use my profile phone
            </Button>
          ) : null} />
        {shows(layout, "mobile") && (
          <TextRow {...row} field="mobile" label="Mobile" type="tel" autoComplete="off" />
        )}
      </div>
      {picture && (
        <PictureRow key={picture} kind={picture} {...row} uploads={uploads}
          available={uploadAvailable} />
      )}
      {more && (
        <CollapsibleSection label="More details" defaultOpen={false}
          className="border-t border-border pt-2">
          <div className="space-y-4">
            {mailbox && (
              <label htmlFor={`${id}-email`} className="flex items-start gap-2 text-xs text-foreground">
                <Checkbox id={`${id}-email`} className="mt-0.5" checked={!!fields.email}
                  onChange={(e) => onChange({ email: e.target.checked ? mailbox : "" })} />
                <span className="min-w-0 break-words">Show my email address, {mailbox}</span>
              </label>
            )}
            <TextRow {...row} field="website" label="Website" autoComplete="off"
              placeholder="example.com" error={website && !canLink(website) ? BAD_LINK : null} />
            {shows(layout, "links") && <LinkRows {...row} />}
            {shows(layout, "address") && (
              <TextRow {...row} field="address" label="Address" autoComplete="off" />
            )}
            {colour && (
              <div className="space-y-1.5">
                <label htmlFor={`${id}-accent`} className={LABEL}>Colour of your name and links</label>
                <div className="flex flex-wrap items-center gap-2">
                  <Input id={`${id}-accent`} type="color" value={colour}
                    className="h-9 w-12 cursor-pointer p-1"
                    onChange={(e) => onChange({ accent: e.target.value })} />
                  {fields.accent && (
                    <Button variant="ghost" size="sm" onClick={() => onChange({ accent: undefined })}>
                      Use the standard colour
                    </Button>
                  )}
                </div>
              </div>
            )}
            <div className="space-y-1">
              <label htmlFor={`${id}-legal`} className={LABEL}>Legal line</label>
              <Textarea id={`${id}-legal`} rows={2} value={fields.legal ?? ""} maxLength={CAPS.legal}
                className="w-full" data-signature-field="legal"
                onChange={(e) => onChange({ legal: e.target.value })} />
              <p className={HINT}>Small grey text under your signature.</p>
            </div>
          </div>
        </CollapsibleSection>
      )}
      {!more && (
        <p className={HINT}>
          {layoutName(layout)} shows only these details, with one number. It takes Mobile when Phone is empty.
        </p>
      )}
    </div>
  );
}
