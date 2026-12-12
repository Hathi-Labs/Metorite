// ── Where the website is made: the install steps (CRM-M10-UX-5, text half) ──
//
// The words come from the table "Install steps for the Embed tab" of
// `project-docs/specs/crm_conversational.md` (CRM-M10, Flow 2). Each platform has
// four short steps. The code comes from the server (`GET /crm/forms/{id}/embed`),
// and this file only picks which one the platform takes.

import type { FormEmbed } from "./types";

export type CodeKind = "script" | "iframe" | "link";

export type Platform = {
  id: string;
  label: string;
  /** Which code the steps ask for. */
  code: CodeKind;
  steps: string[];
  /** The known limit, in one line. Null: none. */
  limit: string | null;
  /** A second line for a case where the first code fails. */
  fallback?: string;
};

export const PLATFORMS: Platform[] = [
  {
    id: "wordpress",
    label: "WordPress",
    code: "script",
    steps: [
      "Open the page in the block editor.",
      'Add a "Custom HTML" block where the form should show.',
      "Paste the code in the block.",
      "Update the page and open it to check the form.",
    ],
    limit: "Some plans strip <script> for authors.",
    fallback: "If a security plugin strips scripts, use the iframe code under Other ways.",
  },
  {
    id: "wix",
    label: "Wix",
    code: "iframe",
    steps: [
      "Open the page in the Wix editor.",
      'Add "Embed code", then choose "Embed HTML".',
      "Paste the code.",
      "Publish the site and open it to check the form.",
    ],
    limit: "Wix blocks external scripts on some plans.",
  },
  {
    id: "shopify",
    label: "Shopify",
    code: "script",
    steps: [
      "In your admin, go to Online Store, then Customize.",
      'Add a "Custom Liquid" section where the form should show.',
      "Paste the code in the section.",
      "Save, then open the page to check the form.",
    ],
    limit: "Checkout pages take no custom code.",
  },
  {
    id: "squarespace",
    label: "Squarespace",
    code: "script",
    steps: [
      "Open the page and add a block where the form should show.",
      'Choose the "Code" block.',
      'Untick "Display Source", then paste the code.',
      "Save and open the page to check the form.",
    ],
    limit: "The Code block needs a paid plan.",
  },
  {
    id: "webflow",
    label: "Webflow",
    code: "script",
    steps: [
      "Open the page in the Designer.",
      'Add an "Embed" element where the form should show.',
      "Paste the code.",
      "Publish the site, then open the live page to check the form.",
    ],
    limit: "The Designer preview does not run it. Publish first.",
  },
  {
    id: "framer",
    label: "Framer",
    code: "script",
    steps: [
      "Open the page in Framer.",
      'Add an "Embed" component where the form should show.',
      'Choose "HTML" and paste the code.',
      "Use Preview, or publish, to check the form.",
    ],
    limit: "The canvas preview may stay blank. Use Preview.",
  },
  {
    id: "google-sites",
    label: "Google Sites",
    code: "link",
    steps: [
      "Open your site in Google Sites.",
      'Choose Insert, then "Embed".',
      'Choose "By URL" and paste the link.',
      "Publish the site and open it to check the form.",
    ],
    limit: "Google Sites runs no script. Only the link works.",
  },
  {
    id: "html",
    label: "Plain HTML",
    code: "script",
    steps: [
      "Open the HTML file of the page.",
      "Find the place where the form should show.",
      "Paste the code there.",
      "Save the file, upload it, and open the page to check the form.",
    ],
    limit: null,
  },
];

/** The choice for a person who does not know. It gives both codes and the words for a web person. */
export const UNKNOWN_ID = "unknown";

export const UNKNOWN_STEPS = [
  "Send these steps, with the code, to the person who looks after your website.",
  "Ask them to paste the script code where the form should show.",
  "If the site blocks scripts, ask them to use the iframe code or the link.",
  "Ask them to tell you when the page is live, then open it to check the form.",
];

export const CHOICES: { value: string; label: string }[] = [
  ...PLATFORMS.map((p) => ({ value: p.id, label: p.label })),
  { value: UNKNOWN_ID, label: "I do not know" },
];

export const platformOf = (id: string): Platform | null => PLATFORMS.find((p) => p.id === id) ?? null;

/** How the script code shows the form (WF-3e). `note` says it in one line. */
export const SHOWS = [
  { id: "inline", label: "Inline", note: "The form stands in the page, where you paste the line." },
  { id: "popup", label: "Popup", note: "A button stands where you paste the line. It opens the form over the page." },
  { id: "tab", label: "Side tab", note: "A tab stays at the right side of the page. It opens the form over the page. Paste the line once, anywhere on the page." },
] as const;
export type ShowId = (typeof SHOWS)[number]["id"];

export const SHOW_HELP = "The words of the button are data-title in the line, and you can change them. An iframe code and a link always show the form itself. After you add it, open the form once, so that we see your website.";

/** The codes of `embed`, with the script code of one way to show the form. */
export function embedAs(embed: FormEmbed, show: ShowId): FormEmbed {
  const script = show === "popup" ? embed.popup_snippet : show === "tab" ? embed.tab_snippet : null;
  return script ? { ...embed, script_snippet: script } : embed;
}

/** The one code that this platform takes, with its name. */
export function codeOf(platform: Platform, embed: FormEmbed): { title: string; text: string } {
  if (platform.code === "link") return { title: "Link", text: embed.hosted_url };
  if (platform.code === "iframe") return { title: "iframe code", text: embed.iframe_snippet };
  return { title: "Script code", text: embed.script_snippet };
}

/** The plain text for a web person. It is copied, and never sent. */
export function shareText(choice: string, formName: string, embed: FormEmbed): string {
  const platform = platformOf(choice);
  const lines: string[] = [`Please put the form "${formName}" on our website.`, ""];
  if (platform) {
    const { title, text } = codeOf(platform, embed);
    lines.push(`Website made with: ${platform.label}`, "", `${title}:`, text, "", "Steps:");
    platform.steps.forEach((s, i) => lines.push(`${i + 1}. ${s}`));
    if (platform.limit) lines.push("", `Good to know: ${platform.limit}`);
    if (platform.fallback) lines.push(platform.fallback);
  } else {
    lines.push("Script code (best):", embed.script_snippet, "", "iframe code (if scripts are blocked):", embed.iframe_snippet, "", "Link (for a site that takes only a link):", embed.hosted_url, "", "Steps:");
    UNKNOWN_STEPS.forEach((s, i) => lines.push(`${i + 1}. ${s}`));
  }
  return lines.join("\n");
}
