/**
 * Which SDK does this frame hold (STU-LAND, task 5554)? The parent builds the SDK for an org on
 * STUDIO_CODE_FIRST_ORGS with `cc.me`, and no other SDK holds that key. This file has no import, so a kit part and
 * the runtime both read it.
 */
function ccOfFrame(): object | null {
  try {
    return (window as unknown as { cc?: object }).cc ?? null;
  } catch {
    return null;
  }
}

/**
 * True in a code-first frame. Off, the runtime keeps main's contract: the rows as the door gave them, main's words of
 * a refused change, no `door.me`, no paint report and no layout lint.
 */
export function codeFirstFrame(): boolean {
  const cc = ccOfFrame();
  return !!cc && Object.prototype.hasOwnProperty.call(cc, "me");
}

/** True in a live frame of an org OFF the fact. False where there is no frame at all, such as a test or the gallery. */
export function mainFrame(): boolean {
  return !!ccOfFrame() && !codeFirstFrame();
}
