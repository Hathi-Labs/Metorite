/**
 * The upload slots of the Studio BFF (STU-FILE Q6, slice 6, task 5774).
 *
 * The BFF reads the whole body of an upload before it forwards it (`req.arrayBuffer()`), so each upload in
 * flight holds up to 15 MiB of the memory of the Next process. These slots bound that before the body read:
 * at most {@link UPLOADS_PER_MEMBER} for each member, and {@link UPLOADS_TOTAL} in the process. A request
 * past a bound gets 503 with `Retry-After`, and nothing reads its body.
 *
 * The count lives in the memory of the process, as `invoke._slot` of the gateway does. The gateway has its
 * own bounds, and they bind for each process of the gateway (Q5).
 *
 * Server only. The route file of Next may export only its verbs, so the slots live here.
 * Fence: `route.test.ts` of `api/studio/[[...path]]`.
 */

/** The uploads in flight for one member. */
export const UPLOADS_PER_MEMBER = 2;
/** The uploads in flight in the process. */
export const UPLOADS_TOTAL = 8;

const byMember = new Map<string, number>();
let total = 0;

/** One taken slot. `release` gives it back once, and a second call does nothing. */
export interface UploadSlot {
  release(): void;
}

/**
 * Take a slot for `member` (the email of the session, never request input). Null when the member or the
 * process is at its bound.
 */
export function takeUploadSlot(member: string): UploadSlot | null {
  const who = member.trim().toLowerCase();
  const mine = byMember.get(who) ?? 0;
  if (mine >= UPLOADS_PER_MEMBER || total >= UPLOADS_TOTAL) return null;
  byMember.set(who, mine + 1);
  total += 1;
  let held = true;
  return {
    release() {
      if (!held) return;
      held = false;
      total -= 1;
      const left = (byMember.get(who) ?? 1) - 1;
      if (left > 0) byMember.set(who, left);
      else byMember.delete(who);
    },
  };
}

/** The slots in use, for a test. */
export function uploadSlotsInUse(): { total: number; members: number } {
  return { total, members: byMember.size };
}

/** Give back every slot. For a test only. */
export function resetUploadSlots(): void {
  byMember.clear();
  total = 0;
}
