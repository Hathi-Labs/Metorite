"use client";

/**
 * The Embed tab of a saved form (CRM-FORMS-UI, task 4934).
 *
 * Four cards, each with a plain explanation, the code in a read-only box and a
 * Copy button: the script (recommended), the iframe, the link and the QR code.
 * The snippets come from the embed library through `embedBridge`, and the
 * host from `formsHost`. The token is public. A draft form takes no
 * submissions, and the tab says so.
 */

import { useEffect, useId, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import { STATUS_WORDS, statusAccentOf } from "../../lib/forms/listModel";
import { StatusChip } from "@/components/StatusChip";
import { EMBED_SOURCE_PATTERN, iframeSnippet, linkSnippet, qrDataUrl, qrSvg, scriptSnippet } from "../../lib/forms/embedBridge";
import { getFormsHost } from "../../lib/forms/formsHost";
import type { FormDef, FormsHost } from "../../lib/forms/types";
import { Card } from "../SettingsCards";

const COPIED_MS = 2000;

/** The words of the tag rule, shown when the tag is wrong. */
export const SOURCE_RULE = "Use letters, digits, - and _ only, up to 40 characters.";

/** Is a source tag usable? Empty means no tag. */
export function sourceState(raw: string): { source: string | undefined; error: string | null } {
  const value = raw.trim();
  if (!value) return { source: undefined, error: null };
  return EMBED_SOURCE_PATTERN.test(value) ? { source: value, error: null } : { source: undefined, error: SOURCE_RULE };
}

/** Copy text. Resolves to an error line, or null on success. */
export async function copyText(text: string): Promise<string | null> {
  try {
    await navigator.clipboard.writeText(text);
    return null;
  } catch {
    return "Could not copy. Select the text and copy it by hand.";
  }
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);
  async function click() {
    const failed = await copyText(text);
    setState(failed ? "failed" : "copied");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), COPIED_MS);
  }
  return (
    <div className="flex items-center gap-2">
      <Button variant="secondary" size="sm" icon={state === "copied" ? "Check" : "Copy"} onClick={() => void click()} aria-label={`Copy ${label}`}>
        {state === "copied" ? "Copied" : "Copy"}
      </Button>
      <span className="text-xs text-muted-foreground" role="status" aria-live="polite">
        {state === "copied" ? "Copied" : state === "failed" ? "Could not copy. Select the text and copy it by hand." : ""}
      </span>
    </div>
  );
}

function CodeBox({ text, label }: { text: string; label: string }) {
  return (
    <Textarea
      readOnly
      aria-label={label}
      value={text}
      rows={Math.min(5, Math.max(2, Math.ceil(text.length / 70)))}
      onFocus={(e) => e.currentTarget.select()}
      className="w-full resize-none font-mono text-xs"
    />
  );
}

function safe<T>(fn: () => T): { value: T | null; error: string | null } {
  try {
    return { value: fn(), error: null };
  } catch (e) {
    return { value: null, error: e instanceof Error ? e.message : "The code cannot be made." };
  }
}

export default function EmbedTab({ form, host = getFormsHost() }: { form: FormDef; host?: FormsHost }) {
  const tagId = useId();
  const [tag, setTag] = useState("");
  const { source, error: tagError } = sourceState(tag);
  const script = safe(() => scriptSnippet(form, host));
  const iframe = safe(() => iframeSnippet(form, host, source));
  const link = safe(() => linkSnippet(form, host, source));
  const [qr, setQr] = useState<{ svg: string; png: string } | null>(null);
  const [qrError, setQrError] = useState<string | null>(null);
  const url = link.value;
  useEffect(() => {
    if (!url) return;
    let live = true;
    Promise.all([qrSvg(url), qrDataUrl(url)])
      .then(([svg, png]) => {
        if (live) {
          setQr({ svg, png });
          setQrError(null);
        }
      })
      .catch(() => live && setQrError("The QR code could not be made."));
    return () => {
      live = false;
    };
  }, [url]);

  return (
    <div className="space-y-4" data-forms-embed="">
      <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>This form is</span>
        <StatusChip accent={statusAccentOf(form.status)} label={STATUS_WORDS[form.status]} />
        <span>
          {form.status === "live"
            ? "Anyone with the link can send you a submission."
            : form.status === "draft"
              ? "Draft forms do not take submissions. Set it to Live when you are ready."
              : "Closed forms do not take submissions."}
        </span>
      </p>

      <Card title="Script" note="Recommended. Paste this one line where the form should appear. It sizes itself.">
        <div className="space-y-2 p-4">
          {script.error ? <p className="text-xs text-destructive" role="alert">{script.error}</p> : <CodeBox text={script.value ?? ""} label="Script code" />}
          {script.value ? <CopyButton text={script.value} label="the script" /> : null}
        </div>
      </Card>

      <Card
        title="Where will you share it?"
        note="Optional. A tag tells you which link brought a lead, such as poster or newsletter. It goes on the iframe, the link and the QR code."
      >
        <div className="space-y-1 p-4">
          <label htmlFor={tagId} className="block text-xs font-medium text-foreground">Source tag</label>
          <Input
            id={tagId}
            value={tag}
            maxLength={40}
            placeholder="poster"
            aria-invalid={tagError ? true : undefined}
            aria-describedby={tagError ? `${tagId}-err` : undefined}
            onChange={(e) => setTag(e.target.value)}
            className="w-full sm:w-64"
          />
          {tagError ? <p id={`${tagId}-err`} className="text-xs text-destructive" role="alert">{tagError}</p> : null}
        </div>
      </Card>

      <Card title="iframe" note="For a site builder that takes an HTML block but not a script.">
        <div className="space-y-2 p-4">
          {iframe.error ? <p className="text-xs text-destructive" role="alert">{iframe.error}</p> : <CodeBox text={iframe.value ?? ""} label="iframe code" />}
          {iframe.value ? <CopyButton text={iframe.value} label="the iframe" /> : null}
        </div>
      </Card>

      <Card title="Link" note="Share it in a message, an email or a social post. It opens the form on its own page.">
        <div className="space-y-2 p-4">
          {link.error ? <p className="text-xs text-destructive" role="alert">{link.error}</p> : <CodeBox text={link.value ?? ""} label="Form link" />}
          {link.value ? <CopyButton text={link.value} label="the link" /> : null}
        </div>
      </Card>

      <Card title="QR code" note="For a poster, a flyer or a screen. A phone camera opens the link above.">
        <div className="flex flex-wrap items-start gap-4 p-4">
          {qr ? (
            // An image of the SVG: nothing is injected into the page.
            // eslint-disable-next-line @next/next/no-img-element
            <img
              alt={`QR code of the link to ${form.name}`}
              src={`data:image/svg+xml;utf8,${encodeURIComponent(qr.svg)}`}
              className="h-40 w-40 rounded-lg border border-border bg-white p-1"
            />
          ) : (
            <div className="flex h-40 w-40 items-center justify-center rounded-lg border border-border text-xs text-muted-foreground" role="status">
              {qrError ?? "Making the code…"}
            </div>
          )}
          <div className="space-y-2">
            {qr ? (
              <Button variant="secondary" size="sm" icon="Download" href={qr.png} download={`${form.name.replace(/[^A-Za-z0-9_-]+/g, "-") || "form"}-qr.png`}>
                Download PNG
              </Button>
            ) : null}
            {url ? <p className="max-w-xs break-all text-xs text-muted-foreground">{url}</p> : null}
          </div>
        </div>
      </Card>
    </div>
  );
}
