/**
 * The words of one JSX text, with no em dash in an Aroh build (AROH-10i,
 * Metorite task 6129). `plain()` in `src/lib/plain.ts` holds the rules. A
 * Metorite build renders the same text as before, so its pages do not change.
 *
 * Wrap the whole text node, with its white space, so that JSX joins its lines
 * the same way as before: `<p><Plain>Not for customers — they sign in</Plain></p>`.
 */
import { plain } from "@/lib/plain";

export default function Plain({ children }: { children: string }) {
  return plain(children);
}
