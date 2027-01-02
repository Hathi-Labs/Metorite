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
/**
 * Task 7406. The same place for a member whom `core` closes, with the roles on. Another member of the same app can have
 * the right, so it speaks of this member only. No role helps, so it names none.
 */
export const CORE_CLOSED_SENTENCE = "You can read this app, but you cannot change its records, because it reads, or has read, records from outside the app.";
/** SHARE-1g-2. The whole app, for a member who reads no object of it. An empty table would say that there is no record. */
export const NO_RECORDS_SENTENCE = "You cannot see the records of this app yet. Ask its owner for a role.";
/** SHARE-1g-2. One block, for a member who does not read its object. */
export const HIDDEN_RECORDS_SENTENCE = "You cannot see these records. Ask the owner of the app for a role.";
/** SHARE-1g-2. A newer publish changed the access of the object. The sentence of the door (`ACCESS_CHANGED_TEXT` of `invoke.py`), so a role is not what helps. */
export const APP_UPDATE_SENTENCE = "The access rules of this app changed after it was installed. Ask the owner of the app to update it, then try again.";
/** SHARE-1g-2. The whole app, when some objects need a role and some need an update. */
export const ROLE_AND_UPDATE_SENTENCE = "You cannot see the records of this app yet. Ask its owner for a role, and to update the app.";
/** SHARE-3a-2a. The bar of a member who writes nothing, when a newer publish stopped some objects and not the others. `part` is an object that nobody reads now. With `core`, no role changes a record, so the words name none. */
export const readSomeSentence = (part: boolean, core = false): string =>
  (part ? "You can read a part of this app." : "You can read this app.") + (core ? " Ask its owner to update the app." : " Ask its owner to update the app, or for a role to change more.");
/** SHARE-1g-2. The two sentences for the answer of an older gateway, which does not say if the role or the version is the reason. */
export const UNKNOWN_RECORDS_SENTENCE = "You cannot see the records of this app now. Ask its owner.";
export const UNKNOWN_HIDDEN_SENTENCE = "You cannot see these records now. Ask the owner of the app.";
/** SHARE-1f-2. The same place for a member who has no role that writes, in an app that gives roles (`can`). */
export const NO_ROLE_SENTENCE = "You can read this app. Ask its owner for a role to change it.";
