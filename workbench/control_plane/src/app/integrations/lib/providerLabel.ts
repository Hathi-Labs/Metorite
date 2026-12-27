/** A provider id in words, for a row subtitle: "google" reads "Google". */
const KNOWN: Record<string, string> = {
  google: "Google",
  microsoft: "Microsoft",
  whatsapp: "WhatsApp",
  salesforce: "Salesforce",
  zoho: "Zoho",
  zoho_books: "Zoho Books",
  hubspot: "HubSpot",
  github: "GitHub",
  slack: "Slack",
  notion: "Notion",
  imap: "IMAP",
  smtp: "SMTP",
  mcp: "MCP",
};

export function providerLabel(provider: string | null | undefined): string {
  // `api:` marks an API connection. It is no word for a member.
  const p = (provider ?? "").trim().replace(/^api:/, "");
  if (!p) return "";
  const known = KNOWN[p.toLowerCase()];
  if (known) return known;
  const words = p.replace(/[-_]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
