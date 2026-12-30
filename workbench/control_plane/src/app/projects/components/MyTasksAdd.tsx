"use client";

/**
 * The add row of My tasks (WS-64 MW-2 and PF-3c, `one_projects_app.md` §9d.3
 * item 2 and §9f.6 item 2).
 *
 * Enter adds the title to the list on the screen. With the plain flow on, the
 * shared capture line shows under the box, as under each other capture box. It
 * reads "Goes to My tasks", or the project of the guess. The task is in its
 * list at once, so it is never in To sort.
 *
 * My tasks does not load the task store (§9 OP-11), and the line needs it. So
 * the first open of the box loads it, and only with the flag on.
 */
import { useState } from "react";

import { CaptureLine } from "@/app/tasks/components/CaptureLine";
import { ensureLive } from "@/app/tasks/lib/ensureLive";
import { plainFlowOn, useCaptureLine } from "@/app/tasks/lib/useCaptureLine";

import type { MyTaskAdd } from "../lib/myTasks";
import { QuickAdd } from "./QuickAdd";

export function MyTasksAdd({ add, onAdd, onAdded, onFiled }: {
  add: MyTaskAdd;
  /** The add with no line: the flag is off, or the store did not load. */
  onAdd: (title: string) => Promise<unknown>;
  /** The task is in the list. */
  onAdded: () => void;
  /** The project took the task, after the Undo time. */
  onFiled: () => void;
}) {
  const [text, setText] = useState("");
  const goes = useCaptureLine({ text, setText, list: add });
  return (
    <QuickAdd
      label={add.label}
      triggerLabel={add.label}
      words={[text, setText]}
      onOpen={() => void plainFlowOn().then((yes) => (yes ? ensureLive() : undefined)).catch(() => undefined)}
      onKey={goes.onTab}
      onAdd={async (title) => {
        if (!goes.on) return void (await onAdd(title));
        // The store says why. This keeps the words in the box.
        if ((await goes.file({ filed: onFiled })) === "failed") throw new Error("It is not added yet. Press Enter to try again.");
        onAdded();
      }}
      below={(focus) => (goes.show ? <CaptureLine control={goes} onDone={focus} className="mt-1" /> : null)}
    />
  );
}
