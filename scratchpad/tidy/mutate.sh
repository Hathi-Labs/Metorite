#!/usr/bin/env bash
# Break each rule once on the box, see the fence fail, then restore.
cd ~/wt-crm-tidy-stages/workbench/control_plane
C=src/app/crm
run() { # name file sed-expr
    sed -i "$3" "$2"
  if git diff --quiet -- "$2"; then echo "MUT $1: NO CHANGE (bad sed)"; else
  out=$(timeout 120 npx vitest run $C/components/crmTidy3a.test.ts $C/components/crmX8b.test.ts 2>&1 | grep -E "Tests +[0-9]" | head -1)
  echo "MUT $1: $out"; fi
  git checkout -q -- "$2"
}
run default-grouping $C/lib/boardShape.ts 's/  keepOrder: false,/  keepOrder: true,/'
run lists-split-in-settings $C/lib/settings.ts '1i // splitClosed'
run module-quiet-default src/components/board/BoardColumn.tsx 's/quiet = false/quiet = true/'
run max-five $C/components/StageTidyCard.tsx 's/open.slice(0, MAX_PROPOSALS)/open.slice(0, 9)/'
run no-write-on-open $C/components/StageTidyCard.tsx 's/\.listRecords(/.patchStatus(/'
run admin-only $C/components/PipelineSettings.tsx 's/{showAdminCards \&\& (show("stages") || show("lead-statuses")) \&\& (/{(show("stages") || show("lead-statuses")) \&\& (/'
run lost-body $C/lib/stageCheck.ts 's/probability: CLAMPED_PROBABILITY.lost ?? 0 }/x: 1 }/'
run lead-copy $C/lib/stageCheck.ts 's/No lead moves and no count changes\./Its leads leave the open count./'
run order-patches $C/lib/stageCheck.ts 's/const target = \[...open, ...won, ...lost\];/const target = [...won, ...lost, ...open];/'
run keeporder-ignored $C/components/KanbanBoard.tsx 's/groupsClosed(shape?.shape) ? splitClosed(all)/true ? splitClosed(all)/'
run later-week $C/lib/stageCheck.ts 's/export const TIDY_LATER_MS = 7 \* 24/export const TIDY_LATER_MS = 70 * 24/'
