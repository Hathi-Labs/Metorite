/**
 * Words of the data door that a kit block needs (STU-L4c-1). `realDoor.ts` calls the network, so a
 * block in the code frame imports the words from here. `realDoor.ts` re-exports them.
 */

/**
 * A 202 of the door: the change waits for an approval card, and nothing is
 * written yet (STU-B2c-2a). It is never a save.
 */
export const WAITING_SENTENCE = "This change waits for an approval, so it is not saved yet.";

/** BRAIN-8c. A core write whose result nobody knows: the app gave no answer. The page never sends it again. */
export const RESULT_UNKNOWN_SENTENCE =
  "Metorite does not know if this change was saved. Open the record and look before you ask for it again.";

/** BRAIN-8c. A preview changes no CRM deal and adds no task. */
export const PREVIEW_WRITE_SENTENCE = "Not sent. A preview changes no record of the CRM or of Projects.";
