"use client";

/**
 * "Light or dark?" (THEME-1, task 4966). The owner, 2026-12-03: sign-up asks
 * the person whether they prefer a light or a dark background, and light is
 * the default.
 *
 * Two parts, one look:
 *
 * - `ModeTiles` is the two tiles. The sign-up form shows them before the
 *   organization exists, and keeps the answer until the first bind
 *   (`saveModeChoice`, `scope.ts`).
 * - `ModeQuestion` is the dialog for an invited member at the first sign-in.
 *   `ThemeProvider` opens it after the server read, and only for a member
 *   who never answered (`modeQuestion.ts` holds the rule). A click on a tile
 *   changes the mode at once, so the page behind the dialog is the preview.
 *   "Continue", the X and Escape all save the mode that shows, and record
 *   the answer in this browser. Light shows first, so a member who skips
 *   gets light.
 *
 * The tiles are one radio group (WAI-ARIA): one tab stop on the checked
 * tile, and each arrow key moves the check and the focus, with wrap.
 *
 * Both exist only behind the design refresh flag (`DESIGN_REFRESH`). The
 * mode saves through the one seam, `useMemberMode` (`syncAppearance.ts`).
 * Copy names the brand through `productName()`, so Aroh says "Aroh".
 */

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { productName } from "@/lib/brand";
import { answerModeQuestion, useModeQuestionOpen } from "@/lib/theme/modeQuestion";
import { themeStorage } from "@/lib/theme/storage";
import { useMemberMode } from "@/lib/theme/syncAppearance";
import type { ThemeMode } from "@/lib/theme/types";

/** The title of the question. */
export const MODE_QUESTION = "Light or dark?";

/** The line under the title. It names the brand. */
export function modeQuestionLead(): string {
  return `Choose how ${productName()} looks. You can change it later in Settings.`;
}

const TILES: readonly { mode: ThemeMode; label: string; hint: string; icon: string }[] = [
  { mode: "light", label: "Light", hint: "A white background", icon: "Sun" },
  { mode: "dark", label: "Dark", hint: "A dark background", icon: "Moon" },
];

/**
 * The tile that an arrow key moves to in a radio group of `total` tiles, or
 * null for any other key. Left and Up go back, Right and Down go on, and
 * both ends wrap (WAI-ARIA radio group).
 */
export function radioKeyTarget(key: string, index: number, total: number): number | null {
  if (total <= 0) return null;
  if (key === "ArrowRight" || key === "ArrowDown") return (index + 1) % total;
  if (key === "ArrowLeft" || key === "ArrowUp") return (index - 1 + total) % total;
  return null;
}

/**
 * A small picture of the app in one mode (THEME-1c, task 5164). The frame
 * takes its own surface tokens from `data-mode-preview` (`globals.css`, in the
 * brand layer), so the dark tile shows dark while the page is light, and the
 * other way round. It is a picture: no text, hidden from a screen reader, and
 * the label under it names the mode.
 */
function ModePreview({ mode }: { mode: ThemeMode }) {
  return (
    <span
      aria-hidden="true"
      data-mode-preview={mode}
      className="flex h-14 w-full overflow-hidden rounded-md border border-border bg-background"
    >
      <span className="w-1/4 shrink-0 border-r border-border bg-card" />
      <span className="flex min-w-0 flex-1 flex-col gap-1 p-1.5">
        <span className="h-1.5 w-2/3 rounded-full bg-foreground/70" />
        <span className="h-1.5 w-1/2 rounded-full bg-muted-foreground/50" />
        <span className="mt-0.5 flex-1 rounded border border-border bg-card" />
      </span>
    </span>
  );
}

/** The two tiles, as one radio group. Light comes first. */
export function ModeTiles({ value, onChange }: { value: ThemeMode; onChange: (mode: ThemeMode) => void }) {
  const onKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    const to = radioKeyTarget(e.key, index, TILES.length);
    if (to === null) return;
    e.preventDefault();
    const next = TILES[to].mode;
    onChange(next);
    e.currentTarget.parentElement?.querySelector<HTMLElement>(`[data-mode="${next}"]`)?.focus();
  };
  return (
    <div role="radiogroup" aria-label={MODE_QUESTION} className="grid grid-cols-2 gap-2" data-testid="mode-tiles">
      {TILES.map((t, i) => (
        <Button
          key={t.mode}
          type="button"
          variant="secondary"
          size="none"
          layout="flex flex-col items-start"
          role="radio"
          aria-checked={value === t.mode}
          // Roving tab stop: only the checked tile is in the tab order.
          tabIndex={value === t.mode ? 0 : -1}
          selected={value === t.mode}
          onClick={() => onChange(t.mode)}
          onKeyDown={(e) => onKeyDown(e, i)}
          // No `w-full`: the grid cell gives the width. The onboarding frame
          // gives a `w-full` button one fixed height (`.rf-frame`), and the
          // tile then clips its text.
          className="min-w-0 gap-2 px-3 py-3 text-left"
          data-mode={t.mode}
        >
          <ModePreview mode={t.mode} />
          <Icon name={t.icon} size={20} className="shrink-0 text-foreground" />
          <span className="block text-sm font-semibold text-foreground">{t.label}</span>
          <span className="block text-xs text-muted-foreground">{t.hint}</span>
        </Button>
      ))}
    </div>
  );
}

/** The dialog at an invited member's first sign-in. */
export function ModeQuestion() {
  const open = useModeQuestionOpen();
  const { mode, setMode } = useMemberMode();
  const current: ThemeMode = mode === "dark" ? "dark" : "light";
  // Every way out saves the mode that shows as the member's own choice. The
  // dialog opens only after the server read, so this never writes over a
  // server copy (`modeQuestion.ts`). next-themes does not change when the
  // mode already shows, so the browser copy is written here, not by the
  // mirror of `ThemeProvider`.
  const done = () => {
    setMode(current);
    themeStorage.setMode(current);
    answerModeQuestion(current);
  };
  return (
    <Modal
      open={open}
      onClose={done}
      title={MODE_QUESTION}
      description={modeQuestionLead()}
      icon="SunMoon"
      size="sm"
      initialFocus={() => document.querySelector<HTMLElement>(`[data-mode="${current}"]`) ?? null}
    >
      <div className="flex flex-col gap-4 p-4" data-testid="mode-question">
        <ModeTiles value={current} onChange={setMode} />
        <div className="flex justify-end">
          <Button onClick={done}>Continue</Button>
        </div>
      </div>
    </Modal>
  );
}
