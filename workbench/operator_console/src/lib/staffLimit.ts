// SERVER-ONLY. The limit on wrong staff secrets, and the log line of each one.
//
// Spec: `operator_signin_and_record.md` §5.2 point 7. Task 7021. It is the twin
// of `operator_breakglass.py` in the Console. That one listens only on the local
// address, so it never sees a guess at this public door.
//
// ⚠️ Call it only AFTER the compare said no. A correct secret never gets here,
// so a person who guesses cannot lock the team out. The other side of that
// promise: the limit gives an alarm and not a wall, so a long random secret is
// still the defence.
//
// ⚠️ ONE bucket for the whole app, with no address in it. The address comes in a
// header that the caller can write.
//
// ⚠️ In process, on purpose. This app has no database and runs one process. A
// restart forgets the marks. `globalThis`, because the build can put a copy of
// this module in each route.

export const WINDOW_MS = 60_000;
export const WRONG_SECRETS_ALLOWED = 5;

type Marks = { wrong: number[]; cookie: { since: number; count: number } | null };

const KEY = Symbol.for("metorite.operator.staffLimit");
const store = globalThis as unknown as { [KEY]?: Marks };

function marks(): Marks {
  return (store[KEY] ??= { wrong: [], cookie: null });
}

/** Forget each mark. For tests. */
export function resetStaffLimit(): void {
  delete store[KEY];
}

/**
 * Count one wrong secret at the sign-in door, and write its log line.
 * True means: over the limit, so answer 429.
 *
 * A call over the limit does not count again. So each place opens one minute
 * after the secret that took it, and a loop cannot hold the bucket shut.
 */
export function wrongStaffSecret(now: number = performance.now()): boolean {
  const m = marks();
  m.wrong = m.wrong.filter((at) => now - at < WINDOW_MS);
  const limited = m.wrong.length >= WRONG_SECRETS_ALLOWED;
  if (!limited) m.wrong.push(now);
  // The facts sit in the message, and the secret never does.
  console.warn(
    limited ? "operator.staff_secret_limited" : "operator.staff_secret_refused",
  );
  return limited;
}

/**
 * Log wrong secrets in the staff COOKIE: the 1st, the 10th, the 100th and so on
 * in a minute, with the number in the line.
 *
 * Each gated route and page compares that cookie, so it is a door for a guess
 * too. It takes no place in the bucket: an old cookie after a change of the
 * secret is no guess, and a page that polls sends it many times. The number
 * tells the two apart, and the steps keep the log small.
 */
export function wrongStaffCookie(now: number = performance.now()): void {
  const m = marks();
  if (!m.cookie || now - m.cookie.since >= WINDOW_MS) {
    m.cookie = { since: now, count: 0 };
  }
  const count = ++m.cookie.count;
  if (/^10*$/.test(String(count))) {
    console.warn(`operator.staff_cookie_refused count=${count}`);
  }
}
