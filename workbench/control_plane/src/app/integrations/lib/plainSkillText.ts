/**
 * Built-in skills: show the words of a skill and hide the work-item ids.
 *
 * The gateway writes each family description for engineers. It may name a
 * board item ("WS-31 CP-13d", "H-229", "task 3112"). A member cannot use an
 * id, so the view removes it and keeps the sentence whole.
 */
/**
 * Standards and product names keep the shape of an id ("SHA-256", "UTF-8",
 * "ISO-8601", "GPT-4", "VAT-5"). They are words for a member, so they stay.
 */
const KEPT_PREFIXES = new Set([
  "AES", "CVE", "ES", "GPT", "GST", "HS", "HTTP", "IEC", "IPV", "ISO", "MD", "PCI", "PS",
  "RFC", "RS", "RSA", "SHA", "SSL", "TDS", "TLS", "UTF", "VAT", "X",
]);

const BOARD_ID = /\b([A-Z]{1,6})-\d+[a-z]*\b/g;

const ID_TOKENS: RegExp[] = [
  /\bWS-[A-Za-z0-9]+\b/g,
  /(?:\bsee )?\b[Tt]ask \d+\b/g,
];

export function plainSkillText(text: string): string {
  let out = text;
  for (const re of ID_TOKENS) out = out.replace(re, "");
  out = out.replace(BOARD_ID, (id: string, prefix: string) => (KEPT_PREFIXES.has(prefix) ? id : ""));
  return out
    .replace(/(?:,\s*)+\)/g, ")")
    .replace(/\s*\(\s*[,\s]*\)/g, "")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\s+([:,.;)])/g, "$1");
}
