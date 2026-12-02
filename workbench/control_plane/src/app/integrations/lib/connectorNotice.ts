// ── The data notice of a local connector (LNK-Q2) ──────────────────────────
//
// ⚠️ DRAFT. The owner has NOT given the wording yet (task 3653, LNK-Q2). This
// file is the ONE slot for it. The approval screen reads nothing else, and
// the owner's words replace the text below in this file only.
//
// The version must equal `DATA_NOTICE_VERSION` in
// `packages/acb_auth/acb_auth/connector_pairing.py`. The approve route
// refuses a version that differs (409 `notice_changed`). The screen then
// never sends the version of that answer. It asks the admin to reload the
// page, so the admin reads the new text first. `connectorPairing.test.ts`
// fences the two values.

/** The version that the screen sends. It mirrors the server's constant. */
export const CONNECTOR_NOTICE_VERSION = "lnk-q2-draft";

/** The marker beside the heading while the text is a draft (LNK-Q2). Remove it with the draft. */
export const CONNECTOR_NOTICE_DRAFT_MARK = "Draft text, waits on the owner";

/** The title of the tick box. */
export const CONNECTOR_NOTICE_TICK = "I have read this notice and I accept it";

/** DRAFT TEXT awaiting owner wording (LNK-Q2). Plain words, one idea each. */
export const CONNECTOR_NOTICE_PARAGRAPHS: readonly string[] = [
  "This connector gives read access to the books on that machine. The books are the ledgers, balances and vouchers that the tools read.",
  "When a member asks the chat about the books, the answer data goes to the AI model vendors in the router chain of Metorite. It also goes to the members that you choose above.",
  "This connector only reads. It cannot change the books.",
  "The copy of the books stays on the customer's machine. Metorite does not store it.",
];
