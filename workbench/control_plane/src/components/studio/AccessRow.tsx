/**
 * One name in the window "Who can use this app": the icon, the name, the line beside it, the facts and the one button.
 * The list of a role (`AppAccessDialog.tsx`) and the list of the shares (`AppShare.tsx`) draw it, so a person looks the
 * same in both.
 *
 * A name is text of another person. The caller puts it through `shown`, and this row draws it as text.
 */
import type { ReactNode } from "react";

import Icon from "@/components/Icon";

/** The touch target of each control on a phone (44 px at the default density). */
export const TOUCH = "max-sm:min-h-11 pointer-coarse:min-h-11";

export default function AccessRow({ subject, icon, name, detail, children, action }: {
  subject: string; icon: string; name: string; detail: string | null; children?: ReactNode; action?: ReactNode;
}) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2" data-subject={subject}>
      <span className="flex min-w-0 flex-1 items-start gap-2">
        <Icon name={icon} className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        <span className="min-w-0">
          <span className="block break-words text-sm text-foreground">{name}</span>
          {detail ? <span className="block break-all text-xs text-muted-foreground">{detail}</span> : null}
          {children}
        </span>
      </span>
      {action}
    </li>
  );
}
