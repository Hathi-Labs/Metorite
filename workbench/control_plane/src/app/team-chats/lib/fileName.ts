/**
 * The name of a group, from the name of the file that the phone made (TC-4).
 *
 * Android writes "WhatsApp Chat with Dispatch.txt", and iPhone writes
 * "WhatsApp Chat - Dispatch.zip". A browser adds " (1)" to a second download.
 * The person can always change the name. So a file with another name gives its
 * own name, and the bare "_chat.txt" of an iPhone gives none.
 */

/** The longest name of a group (`bad_title` of the server). */
export const MAX_NAME = 120;

/** The largest file that the server takes (`team_chats.md` §5). */
export const MAX_FILE_BYTES = 30 * 1024 * 1024;

/** The largest zip when the page opens it itself, and sends no zip (§7.15.9). */
export const MAX_ZIP_BYTES = 256 * 1024 * 1024;

/** The page opens this file, and sends the chat and the files apart. */
export function opensHere(file: { name: string }, filesOn: boolean): boolean {
  return filesOn && /\.zip$/i.test(file.name);
}

const EXPORT_NAME = /^whatsapp chat (?:with |- ?)/i;

export function groupNameFromFile(fileName: string): string {
  const base = fileName
    .replace(/\.(?:txt|zip)$/i, "")
    .replace(/\s*\(\d+\)$/, "")
    .trim();
  if (/^_?chat$/i.test(base)) return "";
  return base.replace(EXPORT_NAME, "").trim().slice(0, MAX_NAME);
}

/** The code of the reason why this file cannot be sent, or null. */
export function refuseFile(file: { name: string; size: number }, filesOn: boolean): string | null {
  if (!/\.(?:txt|zip)$/i.test(file.name)) return "not_a_chat_file";
  if (file.size === 0) return "no_messages";
  if (file.size > (opensHere(file, filesOn) ? MAX_ZIP_BYTES : MAX_FILE_BYTES)) return "too_large";
  return null;
}
