"use client";

/**
 * The banners over the editor of a form that is in use (CRM-M10, FX-7 to FX-11, task 5567).
 * `lib/forms/formBanners.ts` decides what to say. This file only draws it.
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import { accentForHue } from "@/lib/statusAccent";
import { bannerText, formBanners, PART_WORDS, type FormBanner } from "../../lib/forms/formBanners";
import type { Form, FormsLists } from "../../lib/forms/types";

/** A link in a sentence, as the other CRM screens draw one. */
const LINK = "text-left text-primary underline underline-offset-2";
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
  // In a narrow pane the first one shows, and the others wait behind one press.
  const [all, setAll] = useState(false);
  const banners = formBanners(form, lists);
  if (banners.length === 0) return null;
  return (
    <ul className="@container shrink-0 space-y-1 border-b border-border px-4 py-2" aria-label="What needs a fix in this form" data-forms-banners="">
      {banners.map((b, n) => (
        <li key={b.id} className={`items-start gap-2 text-sm text-foreground ${n > 0 && !all ? "hidden @lg:flex" : "flex"}`}>
          <Icon name="TriangleAlert" size={16} className={`mt-0.5 shrink-0 ${AMBER.text}`} aria-hidden />
          <span className="min-w-0 break-words">
            {canFix ? `${b.what} ` : bannerText(b, false)}
            {canFix ? (
              <button type="button" className={LINK} title={PART_WORDS[b.part]} onClick={() => onFix(b.part)}>
                {b.fix}
              </button>
            ) : null}
            {n === 0 && banners.length > 1 && !all ? (
              <button type="button" className={`${LINK} ml-2 @lg:hidden`} onClick={() => setAll(true)}>
                {`${banners.length - 1} more`}
              </button>
            ) : null}
          </span>
        </li>
      ))}
    </ul>
  );
}
