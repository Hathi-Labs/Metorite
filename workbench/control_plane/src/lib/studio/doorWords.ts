/**
 * Words of the data door that a kit block needs (STU-L4c-1). `realDoor.ts` calls the network, so a
 * block in the code frame imports the words from here. `realDoor.ts` re-exports them.
 */

/**
 * A 202 of the door: the change waits for an approval card, and nothing is
 * written yet (STU-B2c-2a). It is never a save.
 */
export const WAITING_SENTENCE = "This change waits for an approval, so it is not saved yet.";

/**
 * BRAIN-8c. The sentence of the CRM or of Projects in an answer of the door, which can name a record. Only the card of
 * the host draws it, and `message` is the sentence for the frame. It is not in `DoorAnswer`, because the kit gives that
 * type to the author of a screen.
 */
export interface HostSentence { host?: string }
export const hostSentence = (answer: object): string | undefined => (answer as HostSentence).host || undefined;

/** BRAIN-8c. A preview changes no CRM deal and adds no task. */
export const PREVIEW_WRITE_SENTENCE = "Not sent. A preview changes no record of the CRM or of Projects.";

/**
 * J2a. A viewer reads an app that another member owns, through an install. The door
 * refuses each write of a viewer with 403 `read_only`.
 */
export const READ_ONLY_SENTENCE = "You can read this app. Only its owner can change it.";
/** SHARE-1f-2. The same place for a member who has no role that writes, in an app that gives roles (`can`). */
export const NO_ROLE_SENTENCE = "You can read this app. Ask its owner for a role to change it.";
