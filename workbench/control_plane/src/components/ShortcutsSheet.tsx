"use client";

/**
 * The `?` sheet of keyboard shortcuts. One sheet for every app that has keys.
 *
 * Projects drew it first (WS-27ab item 3), from its command registry. CRM-X9
 * (WS-53, task 4601) moved it here, so the CRM list draws the same sheet and
 * no app keeps a second one (`crm_platform.md` section 21.4 rule 6).
 *
 * **The caller gives the rows.** The sheet names no app and holds no list of
 * keys. Projects prints `shortcutSections()` from its registry, so `?` cannot
 * drift from the keyboard. The CRM prints `CRM_SHORTCUTS` from
 * `app/crm/lib/recordNav.ts`, beside the rules that read the keys.
 *
 * A row with no keys still appears, marked as palette-only. "Open ⌘K and type
 * it" is a real answer to *how do I do this*.
 *
 * Fences: `app/projects/lib/commands.test.ts` ("the shortcuts sheet is
 * generated, never written") and `app/crm/components/crmX9.test.ts`.
 */

import type { ReactNode } from "react";

import Icon from "@/components/Icon";
import Modal from "@/components/ui/Modal";

/** One row: what it does, the keys in order (`""` for palette-only), an icon. */
export interface ShortcutSheetRow {
  label: string;
  keys: string;
  icon: string;
}

/** One titled block of rows. */
export interface ShortcutSheetSection {
  section: string;
  rows: readonly ShortcutSheetRow[];
}

/**
 * The `?` sheet. `intro` is the one line above the rows. Projects explains its
 * key sequences there (`SequenceIntro`).
 */
export function ShortcutsSheet({
  onClose,
  sections,
  intro,
}: {
  onClose: () => void;
  sections: readonly ShortcutSheetSection[];
  intro?: ReactNode;
}) {
  // WS-27ak — the hand-rolled overlay and its window-Escape listener are gone.
  //
  // That listener existed because the sheet is raised by a KEY rather than by a
  // click, so nothing inside it was focused and a handler on the dialog alone
  // could never see Escape. `Modal` moves focus into the popup on open, and its
  // substrate binds Escape at the document, so the case the listener was
  // written for no longer exists.
  return (
    <Modal
      open
      onClose={onClose}
      // No `label`: `Modal` uses it only when there is no `title`, and there is
      // one. The close button keeps the specific name this sheet had before
      // WS-27ak — a generic "Close" is fine beside a visible title and useless
      // in a screen reader's list of the page's buttons.
      title="Keyboard shortcuts"
      closeLabel="Close the shortcuts sheet"
      icon="Keyboard"
      size="2xl"
      placement="top"
      className="max-h-[80vh]"
    >
      <div className="max-h-[68vh] overflow-y-auto px-3 py-3">
        {intro ? <p className="mb-3 text-[11px] text-muted-foreground">{intro}</p> : null}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {sections.map((section) => (
            <section key={section.section}>
              <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                {section.section}
              </h3>
              <ul className="space-y-0.5">
                {section.rows.map((row) => (
                  <li
                    key={`${section.section}:${row.label}`}
                    className="flex items-center gap-2 rounded px-1 py-1 text-xs text-foreground"
                  >
                    <Icon
                      name={row.icon}
                      className="h-3.5 w-3.5 shrink-0 text-muted-foreground"
                    />
                    <span className="min-w-0 flex-1 truncate">{row.label}</span>
                    {row.keys ? (
                      <Keys keys={row.keys} />
                    ) : (
                      <span className="shrink-0 text-[10px] text-muted-foreground">
                        ⌘K
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </div>
    </Modal>
  );
}

/**
 * The intro line of an app with key sequences. `example` is one of its
 * sequences, such as "g p".
 */
export function SequenceIntro({ example }: { example: string }) {
  const [first, second] = example.split(" ");
  return (
    <>
      Press the keys in order — <Keys keys={example} /> is <em>{first}</em> then{" "}
      <em>{second}</em>, not both together. Anything without keys is one{" "}
      <Keys keys="⌘ K" /> away.
    </>
  );
}

/**
 * One key per `<kbd>`, so "g p" reads as two presses rather than one chord.
 *
 * `inline-flex`, not `flex`: this is used mid-sentence in the intro line as
 * well as at the end of a row, and a block-level flex there broke the sentence
 * across three lines.
 */
export function Keys({ keys }: { keys: string }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-0.5 align-middle">
      {keys.split(" ").map((key, index) => (
        <kbd
          key={`${key}:${index}`}
          className="rounded border border-border bg-muted px-1 text-[10px] text-muted-foreground"
        >
          {key}
        </kbd>
      ))}
    </span>
  );
}
