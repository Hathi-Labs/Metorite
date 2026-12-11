"use client";

/**
 * The banners over the editor of a form that is in use (CRM-M10, FX-7 to FX-11, task 5567).
 * `lib/forms/formBanners.ts` decides what to say. This file only draws it.
 */

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { accentForHue } from "@/lib/statusAccent";
import { bannerText, formBanners, PART_WORDS, type FormBanner } from "../../lib/forms/formBanners";
import type { Form, FormsLists } from "../../lib/forms/types";

const AMBER = accentForHue("amber");

export default function FormBanners({
  form,
  lists,
  canFix,
  onFix,
}: {
  form: Form;
  lists: FormsLists;
  /** A CRM admin. Each other member reads "Ask a CRM admin", and gets no link. */
  canFix: boolean;
  onFix: (part: FormBanner["part"]) => void;
}) {
  const banners = formBanners(form, lists);
  if (banners.length === 0) return null;
  return (
    <ul className="shrink-0 space-y-2 border-b border-border px-4 py-2" aria-label="What needs a fix in this form" data-forms-banners="">
      {banners.map((b) => (
        <li key={b.id} className="flex flex-wrap items-start gap-x-2 gap-y-2 text-sm text-foreground">
          <Icon name="TriangleAlert" size={16} className={`mt-0.5 shrink-0 ${AMBER.text}`} aria-hidden />
          <span className="min-w-0 max-w-[calc(100%-1.5rem)] break-words">{bannerText(b, canFix)}</span>
          {canFix ? (
            <Button variant="ghost" size="sm" className="-my-1.5 shrink-0 max-sm:ml-3" onClick={() => onFix(b.part)}>
              {PART_WORDS[b.part]}
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
