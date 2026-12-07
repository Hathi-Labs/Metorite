"use client";

/**
 * The body of a chat email card (task 5536, owner 2026-12-07).
 *
 * The card opens on the formatted mail: bold, italics, lists and links, as
 * the gateway's converter draws them (`POST /email/markdown/preview`). So the
 * member reads the mail that the recipient gets, with no `**` and no `- `.
 * "Edit text" opens the text box with a small toolbar (bold, italic, list,
 * numbered list, link). The preview stays under it and follows each edit.
 *
 * The body stays Markdown, the format of the card's answer and of the send
 * (`body_markdown`). The toolbar adds marks to the text (`lib/mailBody.ts`),
 * and it never parses and writes the whole body again, so an edit changes
 * only what the member changed.
 *
 * A held card sends text alone. Its preview is the text part, which has no
 * marks either.
 */

import DOMPurify from "dompurify";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import {
  LINK_SCHEMES,
  PREVIEW_TAGS,
  STYLE_THAT_LOADS,
  insertLink,
  linkAddress,
  toggleInline,
  toggleList,
  type BodyEdit,
} from "@/lib/mailBody";

/** The two parts of the mail, as the gateway answers them. */
export interface MailPreview {
  text: string;
  html: string | null;
}

/**
 * True after the member opens "Edit text", until "Done editing". The next
 * card of the page then opens on the text box too: a redraft, or a change of
 * tab, keeps the member where they were.
 */
let editingPreferred = false;

/** The wait after the last key before the preview asks again. */
const PREVIEW_WAIT_MS = 250;

/** The preview of `body` from the gateway's converter. */
export async function fetchMailPreview(body: string, held: boolean): Promise<MailPreview> {
  const res = await fetch("/api/email/markdown/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ body, held }),
  });
  if (!res.ok) throw new Error(`preview ${res.status}`);
  const out = (await res.json()) as Partial<MailPreview>;
  return {
    text: typeof out.text === "string" ? out.text : body,
    html: typeof out.html === "string" ? out.html : null,
  };
}

/**
 * The HTML of the preview, through DOMPurify with the converter's own tags.
 * The gateway sanitized it already (`clean_signature_html`). This is the
 * second gate, in the browser. A style that loads anything drops every style.
 */
export function previewHtml(html: string): string {
  if (typeof window === "undefined") return "";
  const config = {
    ALLOWED_TAGS: PREVIEW_TAGS,
    ALLOWED_ATTR: ["href", "style"],
    ALLOWED_URI_REGEXP: LINK_SCHEMES,
  };
  const clean = DOMPurify.sanitize(html, config);
  return STYLE_THAT_LOADS.test(clean)
    ? DOMPurify.sanitize(html, { ...config, ALLOWED_ATTR: ["href"] })
    : clean;
}

/** The preview of `body`, asked again a short time after each edit. */
function useMailPreview(body: string, held: boolean): { preview: MailPreview | null; failed: boolean } {
  const [preview, setPreview] = useState<MailPreview | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      fetchMailPreview(body, held)
        .then((p) => {
          if (!live) return;
          setPreview(p);
          setFailed(false);
        })
        .catch(() => {
          if (live) setFailed(true);
        });
    }, preview === null ? 0 : PREVIEW_WAIT_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
    // The first preview asks at once. `preview` is read only for that wait.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [body, held]);
  return { preview, failed };
}

/** The look of the preview: the tags of the converter, in the app's type. */
const PREVIEW_CLASS =
  "min-w-0 break-words text-xs leading-relaxed text-foreground " +
  "[&_p]:my-0 [&_p+p]:mt-2 [&_ul]:my-1 [&_ul]:list-disc [&_ul]:pl-5 " +
  "[&_ol]:my-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-0.5 " +
  "[&_h1]:text-sm [&_h1]:font-semibold [&_h2]:text-sm [&_h2]:font-semibold " +
  "[&_h3]:text-xs [&_h3]:font-semibold [&_a]:text-primary [&_a]:underline " +
  "[&_table]:my-1 [&_th]:text-left";

export default function MailBodyField({
  value,
  onChange,
  disabled,
  maxLength,
  held,
  label,
}: {
  value: string;
  onChange: (body: string) => void;
  disabled?: boolean;
  maxLength: number;
  /** True for a held card: the send has no HTML, so the preview has none. */
  held: boolean;
  /** The name of the text box ("Email text", "Reply text"). */
  label: string;
}) {
  // An empty body has nothing to show, so the card opens on the text box.
  const [editing, setEditing] = useState(() => editingPreferred || !value.trim());
  const box = useRef<HTMLTextAreaElement>(null);
  const pending = useRef<BodyEdit | null>(null);
  const { preview, failed } = useMailPreview(value, held);

  // The box is as tall as its text, so no line hides under an inner scroll.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + 2}px`;
    // After a toolbar edit, the selection goes where the edit left it.
    const p = pending.current;
    if (p) {
      pending.current = null;
      el.focus();
      el.setSelectionRange(p.start, p.end);
    }
  }, [value, editing]);

  const apply = useCallback(
    (edit: (text: string, s: number, e: number) => BodyEdit | null) => {
      const el = box.current;
      if (!el || disabled) return;
      const out = edit(value, el.selectionStart, el.selectionEnd);
      if (!out || out.text.length > maxLength) return;
      pending.current = out;
      onChange(out.text);
    },
    [value, onChange, disabled, maxLength],
  );

  const addLink = () =>
    apply((t, s, e) => {
      const raw = window.prompt("Link address (https://…, or an email address)");
      if (raw === null) return null;
      const address = linkAddress(raw);
      if (!address) {
        window.alert("A mail link needs an https, mailto or tel address.");
        return null;
      }
      return insertLink(t, s, e, address);
    });

  const shown =
    preview?.html ? (
      <div
        className={PREVIEW_CLASS}
        data-mail-preview="html"
        dangerouslySetInnerHTML={{ __html: previewHtml(preview.html) }}
      />
    ) : (
      <p className="min-w-0 whitespace-pre-wrap break-words text-xs leading-relaxed text-foreground" data-mail-preview="text">
        {preview ? preview.text : value}
      </p>
    );

  return (
    <div className="space-y-1.5" data-mail-body="" data-max-length={maxLength} data-mail-held={held ? "" : undefined}>
      {editing && (
        <>
          <div className="flex flex-wrap items-center gap-0.5" role="toolbar" aria-label="Format the text">
            <Button variant="ghost" size="icon-xs" icon="Bold" aria-label="Bold" title="Bold" disabled={disabled}
              onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleInline(t, s, e, "bold"))} />
            <Button variant="ghost" size="icon-xs" icon="Italic" aria-label="Italic" title="Italic" disabled={disabled}
              onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleInline(t, s, e, "italic"))} />
            <Button variant="ghost" size="icon-xs" icon="List" aria-label="Bulleted list" title="Bulleted list" disabled={disabled}
              onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleList(t, s, e, "bullet"))} />
            <Button variant="ghost" size="icon-xs" icon="ListOrdered" aria-label="Numbered list" title="Numbered list" disabled={disabled}
              onMouseDown={(e) => e.preventDefault()} onClick={() => apply((t, s, e) => toggleList(t, s, e, "number"))} />
            <Button variant="ghost" size="icon-xs" icon="Link2" aria-label="Link" title="Link" disabled={disabled}
              onMouseDown={(e) => e.preventDefault()} onClick={addLink} />
          </div>
          <Textarea
            ref={box}
            aria-label={label}
            rows={4}
            value={value}
            maxLength={maxLength}
            onChange={(e) => onChange(e.target.value)}
            disabled={disabled}
            className="w-full resize-none overflow-hidden font-mono text-xs"
          />
          <p className="text-[10px] text-muted-foreground">
            {held ? "The email goes as plain text. It reads:" : "The recipient sees:"}
          </p>
        </>
      )}
      <div className="rounded-md border border-border px-2.5 py-2" aria-label="The email as it goes out" data-mail-shown="">
        {shown}
      </div>
      {failed && (
        <p className="text-[10px] text-muted-foreground" data-mail-preview-failed="">
          The formatted view did not load. The text shows as you wrote it.
        </p>
      )}
      <Button variant="text" size="sm" icon={editing ? "Check" : "Pencil"} disabled={disabled}
        onClick={() => {
          editingPreferred = !editing;
          setEditing(!editing);
        }} data-mail-edit="">
        {editing ? "Done editing" : "Edit text"}
      </Button>
    </div>
  );
}
