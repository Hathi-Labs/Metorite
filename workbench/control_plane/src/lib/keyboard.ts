/**
 * Keyboard predicates shared by every app.
 *
 * `isTypingTarget` existed as one good implementation in
 * `app/projects/lib/commands.ts` and **seven hand-rolled copies** elsewhere
 * (`tasks/page.tsx`, `tasks/InboxView.tsx`, `tasks/UndoToast.tsx`,
 * `tasks/ClarifyModal.tsx`, `tasks/ClarifyPanel.tsx`, `email/page.tsx`), each
 * spelling out `tagName === "INPUT" || …`. They already disagree: only the
 * Projects one counts a `<select>`, so a shortcut fired while a dropdown had
 * focus in one app and not in another.
 *
 * A global undo shortcut makes that divergence dangerous rather than untidy —
 * Ctrl+Z inside a text field must reach the BROWSER, not the app, or typing a
 * note and pressing undo reverts somebody's task instead of their sentence. So
 * the predicate is stated once here, and `projects/lib/commands.ts` re-exports
 * it so its callers are unchanged.
 */

/** Is the event's target a field where the user is typing?
 *
 *  A listbox option counts, the way a `<select>` does: a letter typed on
 *  one is type-ahead inside the list (`components/ui/StatusMenu.tsx`), and
 *  must not also fire an app shortcut. */
export function isTypingTarget(
  target:
    | {
        tagName?: string;
        isContentEditable?: boolean;
        getAttribute?: (name: string) => string | null;
        classList?: { contains: (name: string) => boolean };
        closest?: (selector: string) => unknown;
      }
    | null
    | undefined,
): boolean {
  if (!target) return false;
  if (target.isContentEditable === true) return true;
  if (target.getAttribute?.("role") === "option") return true;
  // Monaco 0.55 types into a `div.native-edit-context` (the EditContext API),
  // which is not a field and is not contentEditable. Anything inside a Monaco
  // editor counts, so "/" and the other single keys stay in the text.
  if (target.classList?.contains("native-edit-context")) return true;
  if (target.closest?.(".monaco-editor, .native-edit-context")) return true;
  const tag = (target.tagName ?? "").toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select";
}

/**
 * Did the key come from inside an open menu or dialog? Then the key is theirs.
 * A page listener on `window` still sees it, and it must not act: one Escape
 * closes one thing (task 7308). The page cannot know about a menu that a part
 * of the task card opened, so it asks the event.
 */
export function isInPopup(
  target: { closest?: (selector: string) => unknown } | null | undefined,
): boolean {
  return Boolean(target?.closest?.('[role="menu"], [role="dialog"], [role="alertdialog"]'));
}

/**
 * Is this browser on a Mac, an iPhone or an iPad? Only for the WORDS of a key, such as "⌘B" or
 * "Ctrl+B". A key check takes Ctrl or Cmd on every platform (`hasCommandModifier`).
 * `SidebarFold.tsx` and the Studio IDE share it (ONE-1a), so the rule has one copy.
 */
export function isMacPlatform(nav: { platform?: string } | undefined = typeof navigator === "undefined" ? undefined : navigator): boolean {
  return nav !== undefined && /mac|iphone|ipad/i.test(nav.platform ?? "");
}

/** The modifier that means "application command" on this platform. */
function hasCommandModifier(event: {
  ctrlKey: boolean;
  metaKey: boolean;
}): boolean {
  // Either, rather than platform-sniffing: a Mac user on an external PC
  // keyboard presses Ctrl, and nobody has a use for Ctrl+Z meaning something
  // else. `navigator.platform` is deprecated and lies under emulation anyway.
  return event.ctrlKey || event.metaKey;
}

export interface ShortcutEvent {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
}

/** Ctrl/Cmd+Z, and not the redo variant. */
export function isUndoShortcut(event: ShortcutEvent): boolean {
  if (!hasCommandModifier(event) || event.altKey) return false;
  return event.key.toLowerCase() === "z" && !event.shiftKey;
}

/**
 * Ctrl/Cmd+Shift+Z, or Ctrl+Y.
 *
 * Both, because the two conventions are split down the middle — Shift+Z is the
 * Mac and web-app norm, Ctrl+Y the Windows-desktop one — and a user whose
 * muscle memory is the other one experiences "redo is broken", not "redo is
 * bound differently".
 */
export function isRedoShortcut(event: ShortcutEvent): boolean {
  if (!hasCommandModifier(event) || event.altKey) return false;
  const key = event.key.toLowerCase();
  return (key === "z" && event.shiftKey) || (key === "y" && !event.shiftKey);
}
