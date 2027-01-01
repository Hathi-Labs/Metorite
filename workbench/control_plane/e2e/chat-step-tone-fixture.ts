/**
 * The runs of the failed-step suite (task 6982): `chat-step-tone.spec.ts` asserts on them, and
 * `visual/step-tone.visual.ts` captures them. `install` of `chat-step-narration-fixture.ts` serves
 * them. The stream holds before the tail, so a test can look at the turn while it works.
 */
type Ev = Record<string, unknown>;

const call = (id: string, name: string, args: Ev, success: boolean, result: string): Ev[] => [
  { type: "tool_start", id, name, args },
  { type: "tool_end", id, name, args, success, result },
];
const answer = (words: string): Ev[] => [
  { type: "message_start", messageId: "m-1" },
  { type: "delta", content: words, messageId: "m-1" },
  { type: "message_end", messageId: "m-1" },
  { type: "done" },
];

export const RETRIED_ANSWER = "Lutz has 4 open purchase orders, and the task to call them is there.";
export const UNDONE_ANSWER = "I could not add the task. Ask an admin for the right to add tasks.";

const NEW_TASK = { title: "Call Lutz about PO-1182", project: "Purchasing" };
/** The shape that the skill prints after a write (`receiptIdOf` in `ProjectToolCards.tsx`). */
const CREATED = "Created: Call Lutz about PO-1182\nfull_id: 11111111-2222-4333-8444-555555555555";
const BUSY = "The service is busy. Try again in a moment.";

/** A read and a write that fail, and the same two calls again, which work. */
export const retried = {
  head: [
    ...call("t-1", "find_tasks", { query: "Lutz" }, false, BUSY),
    ...call("t-2", "find_tasks", { query: "Lutz purchase orders" }, true, "4 purchase orders"),
    ...call("t-3", "create_task", NEW_TASK, false, BUSY),
  ],
  tail: [...call("t-4", "create_task", NEW_TASK, true, CREATED), ...answer(RETRIED_ANSWER)],
};

/** A write that fails, and nothing replaces it. */
export const undone = {
  head: [
    ...call("t-1", "find_tasks", { query: "Lutz" }, true, "4 purchase orders"),
    ...call("t-2", "create_task", NEW_TASK, false, "You have no right to add a task to this project."),
  ],
  tail: answer(UNDONE_ANSWER),
};

/** A write that fails, and then a card that waits on the member while the turn runs. */
export const waits = {
  head: [
    ...call("t-1", "create_task", NEW_TASK, false, "You have no right to add a task to this project."),
    { type: "tool_start", id: "t-2", name: "send_email", args: {} },
    { type: "custom", name: "confirmation_requested", value: {
      request_id: "c".repeat(32), title: "Send this email?", detail: "From Work", context: "Hello",
    } },
  ],
  tail: [{ type: "done" }],
};
