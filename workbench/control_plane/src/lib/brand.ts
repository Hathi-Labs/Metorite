/**
 * The brand layer (AROH-3, Metorite task 4240, epic 4236).
 *
 * One setting, `BRAND`, picks the words that a customer sees: the product
 * name, the legal name, the description and the mail sender name. The values
 * are `metorite` (the default) and `aroh`. An empty or unknown value reads as
 * Metorite, so a typo never rebrands Metorite.
 *
 * `next.config.ts` copies `BRAND` into `NEXT_PUBLIC_BRAND` at `next build`,
 * the same way `DEPLOY_ENV` works (`lib/deploy/deployEnv.ts`). A change needs
 * a rebuild. Client components read the value too, so it is a public name. It
 * is not a secret.
 *
 * ⚠️ The table below is a COPY. The master is
 * `packages/acb_common/acb_common/brand.py`. Keep the JSON between the two
 * markers equal to it. Fence: `tests/unit/test_brand_layer.py`, and
 * `src/lib/brand.test.ts` for the default.
 *
 * ⚠️ Brand layer only. Do not rename an identifier (`MetoriteMark` keeps its
 * name). Do not add a colour here: the design system is one seam.
 */

export type BrandKey = "metorite" | "aroh";

export type Brand = {
  key: BrandKey;
  product_name: string;
  legal_name: string;
  description: string;
  console_name: string;
  mail_from_name: string;
  /** The host where members sign in, or "" while the brand has no domain. */
  app_host: string;
  /** The host of the MCP server, or "" while the brand has no server. */
  mcp_host: string;
  /**
   * The host of the public forms of CRM-M10 (`/f/<token>`), or "" while the
   * brand has no forms host. The server builds each form link from it, with
   * `forms_base_url()` in `brand.py`. S5 (task 4938).
   */
  forms_host: string;
  /** Where "Contact us" writes to, or "" while the brand has no address (HLP-1). */
  support_mail: string;
};

// BRANDS-TABLE-START
const BRANDS: Record<BrandKey, Brand> = {
  "metorite": {
    "key": "metorite",
    "product_name": "Metorite",
    "legal_name": "Hathi Labs",
    "description": "Metorite, the AI company operating system.",
    "console_name": "Metorite Operator Console",
    "mail_from_name": "Metorite",
    "app_host": "app.metorite.com",
    "mcp_host": "mcp.metorite.com",
    "forms_host": "forms.metorite.com",
    "support_mail": "vjvarada@hathilabs.com"
  },
  "aroh": {
    "key": "aroh",
    "product_name": "Aroh",
    "legal_name": "Dewin",
    "description": "Aroh, the AI company operating system.",
    "console_name": "Aroh Operator Console",
    "mail_from_name": "Aroh",
    "app_host": "app.aroh.si",
    "mcp_host": "mcp.aroh.si",
    "forms_host": "forms.aroh.si",
    "support_mail": ""
  }
};
// BRANDS-TABLE-END

export const DEFAULT_BRAND: BrandKey = "metorite";

/** Read `raw` as a brand key. Anything that is not a known key is Metorite. */
export function brandKey(raw: string | undefined | null): BrandKey {
  return (raw ?? "").trim().toLowerCase() === "aroh" ? "aroh" : DEFAULT_BRAND;
}

/** The brand for the raw setting `raw`. */
export function brandFor(raw: string | undefined | null): Brand {
  return BRANDS[brandKey(raw)];
}

/**
 * The attribute on <html> that names the brand (AROH-3d, task 4568). The
 * brand block of `globals.css` keys off it to set the brand's accent.
 */
export const BRAND_ATTRIBUTE = "data-brand";

/**
 * The <html> attributes of brand `b`. The default brand gets none, so the
 * markup of a Metorite page does not change. Another brand gets
 * `data-brand="<key>"`. Fence: `brandLayer.test.ts`.
 */
export function brandAttributes(b: Brand = brand()): Record<string, string> {
  return b.key === DEFAULT_BRAND ? {} : { [BRAND_ATTRIBUTE]: b.key };
}

/**
 * True when brand `b` has its own look (AROH-10b, task 6046): the Aroh look of
 * `project-docs/specs/aroh_look.md`. A layout that differs for the look reads
 * this helper, and never a second check of the brand. The colours of the look
 * are in the brand layer of `globals.css`, never here.
 */
export function arohLook(b: Brand = brand()): boolean {
  return b.key === "aroh";
}

/**
 * The brand of this build. `process.env.NEXT_PUBLIC_BRAND` must be spelled
 * whole here: Next inlines only a literal `process.env.NEXT_PUBLIC_*` read.
 */
export function brand(): Brand {
  return brandFor(process.env.NEXT_PUBLIC_BRAND);
}

/**
 * Where members sign in, as a staff screen names it: the host when the brand
 * has one ("app.metorite.com"), or "the Aroh app" while it has none.
 */
export function signInPlace(): string {
  const b = brand();
  return b.app_host || `the ${b.product_name} app`;
}

/**
 * The MCP address of brand `b` (AROH-3e, task 4808): `https://<mcp_host>/mcp`,
 * or "" while the brand has no MCP host. Metorite gives
 * "https://mcp.metorite.com/mcp". The master is `mcp_url()` in `brand.py`.
 */
export function mcpUrl(b: Brand = brand()): string {
  return b.mcp_host ? `https://${b.mcp_host}/mcp` : "";
}

/** The server name in the MCP config of a client: the brand key. */
export function mcpServerName(b: Brand = brand()): string {
  return b.key;
}

/**
 * A short slug of an organization: lower case, `[a-z0-9-]`. Runs of other characters become one `-`, and the ends are
 * trimmed. Empty in, empty out. The twin is `org_slug()` in
 * `packages/acb_playbook/acb_playbook/kit_zip.py`. Both keep the same cases
 * (`brandMcp.test.ts`, `tests/unit/test_brand_mcp.py`).
 */
export function mcpOrgSlug(raw: string | null | undefined): string {
  return (raw ?? "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

/**
 * The server name that `claude mcp add --scope project` writes to `.mcp.json`:
 * `<brand>-<org>`, or the brand alone when the org has no slug (task 5120).
 * One name for each organization, so a repo can hold two.
 */
export function claudeServerName(org: string | null | undefined, b: Brand = brand()): string {
  const slug = mcpOrgSlug(org);
  return slug ? `${mcpServerName(b)}-${slug}` : mcpServerName(b);
}

/** The product name of this build: "Metorite" by default. */
export function productName(): string {
  return brand().product_name;
}

/** Where "Contact us" writes to in this build, or "" for no such row (HLP-1). */
export function supportMail(): string {
  return brand().support_mail;
}

/**
 * The public Terms and Privacy pages of brand `b`, or null while the brand
 * has none (task 6341). The sign-in card links them. Aroh has both on its
 * site (aroh-web `src/pages`, served as /terms and /privacy). Metorite has no
 * public page yet, so its card shows no line.
 */
export function legalPages(b: Brand = brand()): { terms: string; privacy: string } | null {
  return b.key === "aroh" ? { terms: "https://aroh.si/terms", privacy: "https://aroh.si/privacy" } : null;
}
