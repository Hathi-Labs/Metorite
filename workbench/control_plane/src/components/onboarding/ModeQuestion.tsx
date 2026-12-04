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
 *   `ThemeProvider` opens it (`modeQuestion.ts`). A click on a tile changes
 *   the mode at once, so the page behind the dialog is the preview.
 *   "Continue", the X and Escape all keep the mode that shows. Light shows
 *   first, so a member who skips gets light.
 *
 * Both exist only behind the design refresh flag (`DESIGN_REFRESH`). The
 * mode saves through the one seam, `useMemberMode` (`syncAppearance.ts`).
 * Copy names the brand through `productName()`, so Aroh says "Aroh".
 */

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { productName } from "@/lib/brand";
import { closeModeQuestion, useModeQuestionOpen } from "@/lib/theme/modeQuestion";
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

/** The two tiles, as one radio group. Light comes first. */
export function ModeTiles({ value, onChange }: { value: ThemeMode; onChange: (mode: ThemeMode) => void }) {
  return (
    <div role="radiogroup" aria-label={MODE_QUESTION} className="grid grid-cols-2 gap-2" data-testid="mode-tiles">
      {TILES.map((t) => (
        <Button
          key={t.mode}
          type="button"
          variant="secondary"
          size="none"
          layout="flex flex-col items-start"
          role="radio"
          aria-checked={value === t.mode}
          selected={value === t.mode}
          onClick={() => onChange(t.mode)}
          // No `w-full`: the grid cell gives the width. The onboarding frame
          // gives a `w-full` button one fixed height (`.rf-frame`), and the
          // tile then clips its text.
          className="min-w-0 gap-2 px-3 py-3 text-left"
          data-mode={t.mode}
        >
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
  // Every way out saves the mode that shows as the member's own choice.
  const done = () => {
    setMode(current);
    closeModeQuestion();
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
