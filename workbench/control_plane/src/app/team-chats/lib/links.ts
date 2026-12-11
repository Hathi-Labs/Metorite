/**
 * Web addresses in a message (`team_chats.md` §8). A pure function: it splits
 * the text into plain parts and links. It parses no HTML, and a part's text
 * is always the text of the message, so no word in a link is masked.
 *
 * A link is an `http` or `https` address that holds only printable ASCII, has
 * a host with a dot, and has no user or password. An address with a bidi
 * control, an invisible or a non-ASCII character stays plain text, because a
 * member could not tell it from another address by eye. Nothing else is a
 * link: `www.x.com`, `javascript:`, `data:` and a relative path stay text.
 */

export type TextPart = { kind: "text"; text: string } | { kind: "link"; text: string; href: string };

/** Where a candidate starts. It ends at a space or at a character no address holds. */
const CANDIDATE = /(?<![A-Za-z0-9])https?:\/\/[^ \t\r\n\f\v<>"'`\\]+/gi;
/** The marks that end a sentence. They are not part of an address. */
const TRAILING = ".,)!?";
/** Printable ASCII only: this leaves out bidi controls, invisible and non-ASCII characters. */
const PRINTABLE_ASCII = /^[\x21-\x7e]+$/;

/** The candidate with no mark at its end. It walks back from the end, one time. */
function trimmed(candidate: string): string {
  let end = candidate.length;
  while (end > 0 && TRAILING.includes(candidate[end - 1])) end -= 1;
  return candidate.slice(0, end);
}

/** The address, or null when the candidate is not safe to link. */
function safeAddress(candidate: string): string | null {
  if (!PRINTABLE_ASCII.test(candidate)) return null;
  let url: URL;
  try {
    url = new URL(candidate);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  if (url.username !== "" || url.password !== "") return null;
  if (!url.hostname.includes(".")) return null;
  return candidate;
}

/** Split `text` into plain parts and links. The parts joined give `text` back. */
export function splitLinks(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let at = 0;
  const plain = (end: number) => {
    if (end > at) parts.push({ kind: "text", text: text.slice(at, end) });
    at = end;
  };
  for (const m of text.matchAll(CANDIDATE)) {
    const start = m.index ?? 0;
    const candidate = trimmed(m[0]);
    if (!safeAddress(candidate)) continue;
    plain(start);
    parts.push({ kind: "link", text: candidate, href: candidate });
    at = start + candidate.length;
  }
  plain(text.length);
  return parts;
}
