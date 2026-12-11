"use client";

/**
 * The banners over the editor of a form that is in use (CRM-M10, FX-7 to FX-11, task 5567).
 * `lib/forms/formBanners.ts` decides what to say. This file only draws it.
 */

import Icon from "@/components/Icon";
import { accentForHue } from "@/lib/statusAccent";
import { formBanners } from "../../lib/forms/formBanners";
import type { Form, FormsLists } from "../../lib/forms/types";

const AMBER = accentForHue("amber");

export default function FormBanners({ form, lists }: { form: Form; lists: FormsLists }) {
  const banners = formBanners(form, lists);
  if (banners.length === 0) return null;
  return (
    <ul className="shrink-0 space-y-1 border-b border-border px-4 py-2" aria-label="What needs a fix in this form" data-forms-banners="">
      {banners.map((b) => (
        <li key={b.id} className="flex items-start gap-2 text-sm text-foreground">
          <Icon name="TriangleAlert" size={16} className={`mt-0.5 shrink-0 ${AMBER.text}`} aria-hidden />
          <span className="min-w-0 break-words">{b.text}</span>
        </li>
      ))}
    </ul>
  );
}
