"use client";

/**
 * The card `formPreview` (CRM-M10 WF-6b, task 5906): a form that Mira made, as a picture of itself, with
 * Open. Its data is the form id and nothing else. The page is `GET /crm/forms/{id}/preview` through the CRM
 * proxy, the page that a visitor sees with submit off, in the `PageFrame` of the editor: `sandbox=""`, so
 * no script, no post and no link. A page that reads 404 says the form is gone. A member with no CRM, or no
 * access, reads a plain sentence. While the Forms tab shows the same form, the card draws nothing.
 */

import { useEffect, useState } from "react";

import { PageFrame } from "@/app/crm/components/forms/FormPreview";
import {
  FORM_CARD_LOADING,
  formCardHref,
  formCardId,
  formCardWords,
  FORM_CARD_FAILED,
  useShownForm,
} from "@/app/crm/lib/forms/formCard";
import { useCardFold } from "@/components/ui/Collapsible";
import { CARD_BOX, G_FRAME, MUTED, T_INDIGO, TemplateBody, TemplateHead } from "@/components/genui/templateFrame";

/** The most of the page that the card shows, in CSS pixels. The card is a picture, not the form. */
const PICTURE_HEIGHT = 300;

type Read = { html: string } | { words: string; gone: boolean } | null;

export default function FormPreviewCard({ data }: { data: Record<string, unknown> }) {
  const id = formCardId(data);
  const shown = useShownForm();
  const fold = useCardFold();
  const [read, setRead] = useState<{ id: string; got: Read } | null>(null);
  const hidden = id !== null && shown === id;
  useEffect(() => {
    if (!id || hidden) return;
    const stop = new AbortController();
    fetch(`/api/crm/forms/${encodeURIComponent(id)}/preview`, { signal: stop.signal })
      .then(async (res) => {
        const page = res.headers.get("content-type")?.startsWith("text/html") && !res.redirected;
        if (res.ok && page) return { html: await res.text() };
        return { words: formCardWords(res.ok ? 0 : res.status), gone: res.status === 404 };
      })
      .catch(() => (stop.signal.aborted ? null : { words: FORM_CARD_FAILED, gone: false }))
      .then((got) => got && setRead({ id, got }));
    return () => stop.abort();
  }, [id, hidden]);
  if (hidden) return null;
  const got = read && read.id === id ? read.got : null;
  const href = id && got && "html" in got ? formCardHref(id) : null;
  return (
    <div className={fold ? `${G_FRAME} ${T_INDIGO}` : undefined} style={fold ? CARD_BOX : undefined} data-form-preview-card="">
      <TemplateHead icon="ClipboardList" title="Web form" href={href} />
      <TemplateBody>
        {got && "html" in got ? (
          <div style={{ maxHeight: PICTURE_HEIGHT, overflow: "hidden", borderRadius: "var(--radius)" }} data-form-preview-picture="">
            <PageFrame html={got.html} kind="phone" narrow />
          </div>
        ) : (
          <div role="status" style={MUTED} data-form-preview-said="">
            {!id ? FORM_CARD_FAILED : got ? got.words : FORM_CARD_LOADING}
          </div>
        )}
      </TemplateBody>
    </div>
  );
}
