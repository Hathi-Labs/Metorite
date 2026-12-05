/**
 * The small stage bar of a pipeline tile on the CRM Home (AH-5,
 * `navigation_shell.md` §4.6.9a, Places).
 *
 * One segment for each lane that holds a deal, in the order of the board.
 * Each segment grows by its count (`flex-grow`), so the bar computes no total
 * and no share. The hue of a stage comes from `stageAccent` (`lib/board.ts`),
 * the one rule of a CRM stage colour. The read sends no stored colour, so the
 * type and the name decide, as they do for a Mirror stage.
 *
 * Colour is never the only signal: the bar has a label with each stage and
 * its count, for a screen reader and as the hover text.
 */
import { stageAccent } from "../lib/board";
import type { CrmMode } from "../lib/connect";
import type { HomeStage } from "../lib/crmHome";
import type { StatusType } from "../lib/types";

export function HomeStageBar({ stages, mode }: { stages: readonly HomeStage[]; mode: CrmMode }) {
  const shown = stages.filter((s) => s.count > 0);
  if (shown.length === 0) {
    return <div className="h-1.5 w-full rounded-full bg-muted" aria-hidden="true" />;
  }
  const words = shown.map((s) => `${s.name}: ${s.count}`).join(", ");
  return (
    <div className="flex h-1.5 w-full gap-px overflow-hidden rounded-full bg-muted" role="img" aria-label={words} title={words}>
      {shown.map((s) => (
        <span
          key={s.status_id}
          className={stageAccent({ color: "", type: s.type as StatusType, name: s.name }, mode).dot}
          style={{ flexGrow: s.count, flexBasis: 0 }}
        />
      ))}
    </div>
  );
}

export default HomeStageBar;
