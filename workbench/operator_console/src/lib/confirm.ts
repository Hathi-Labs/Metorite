/** True when the person typed the name of the target. Spaces at the ends do
 *  not count. Case does: the name of a customer to purge is copied, not
 *  remembered. An empty target never matches, so a missing name never opens a
 *  destructive act. */
export function typedMatches(typed: string, target: string): boolean {
  const want = target.trim();
  return want !== "" && typed.trim() === want;
}
