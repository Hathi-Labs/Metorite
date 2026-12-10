"use client";

/**
 * One row action button of a Studio Table (`ai_studio.md` §14 D33, STU task 4849).
 *
 * The button runs a declared action with args bound to fields of this row (`lib/studio/rowAction.ts`).
 * - With `confirm`, the button only OPENS `ConfirmDialog`. Cancel sends nothing. Confirm sends one
 *   `door.run(action, args)` through `createAskFlow`. A refusal shows the words of the door in the
 *   dialog, and the dialog stays open.
 * - Without `confirm` (a known read), the button is `TypedActionButton`, which runs at once.
 *
 * Fence: `StudioRowAction.test.ts`.
 */
import { useMemo, useSyncExternalStore } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import type { Row, StudioDataDoor } from "@/lib/studio/dataDoor";
import { createAskFlow } from "@/lib/studio/deleteRecord";
import { rowActionCopy, rowArgs, type RowAction } from "@/lib/studio/rowAction";
import { TypedActionButton } from "@/lib/studio/TypedActionButton";

export interface StudioRowActionProps {
  door: StudioDataDoor;
  spec: RowAction;
  row: Row;
  /** The words that name the row in the dialog, or null. */
  subject?: string | null;
}

export default function StudioRowAction({ door, spec, row, subject = null }: StudioRowActionProps) {
  const args = rowArgs(spec, row);
  const argsKey = JSON.stringify(args);
  if (!spec.confirm) {
    return (
      <TypedActionButton door={door} label={spec.label} variant="secondary" size="sm"
        action={{ kind: "typed", id: spec.action, args, sentence: spec.label }} />
    );
  }
  return <AskFirst door={door} spec={spec} args={args} argsKey={argsKey} subject={subject} />;
}

function AskFirst({ door, spec, args, argsKey, subject }: {
  door: StudioDataDoor; spec: RowAction; args: Record<string, unknown>; argsKey: string; subject: string | null;
}) {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const flow = useMemo(() => createAskFlow(door, spec.action, args), [door, spec.action, argsKey]);
  const st = useSyncExternalStore(flow.subscribe, flow.getState, flow.getState);
  const copy = rowActionCopy(spec.label, subject, spec.confirmText);
  return (
    <>
      <Button type="button" variant="secondary" size="sm" data-row-action={spec.action} onClick={flow.ask}>
        {spec.label}
      </Button>
      <ConfirmDialog
        open={st.open}
        title={copy.heading}
        subject={copy.subject}
        body={copy.body}
        confirmLabel={copy.confirmLabel}
        confirmVariant="primary"
        icon="Play"
        busy={st.busy}
        onCancel={flow.cancel}
        onConfirm={() => { void flow.confirm(); }}
      >
        {st.error ? (
          <p role="alert" className="rounded-md bg-destructive/10 px-2 py-1 text-xs text-destructive">{st.error}</p>
        ) : null}
      </ConfirmDialog>
    </>
  );
}
