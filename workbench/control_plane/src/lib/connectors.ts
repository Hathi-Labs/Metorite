/**
 * The connector list (WS-54 IN-11): the providers that a member can connect.
 *
 * The one source is `packages/acb_common/acb_common/connector_list.json`.
 * `connectors.generated.ts` is written from it by `scripts/gen_connectors.py`,
 * and `tests/unit/test_connector_list.py` fails when it is stale. The Python
 * reader is `acb_common.connector_list`. The file holds no credential.
 * Spec: `project-docs/specs/integrations_console.md` §3.7 rule 3.
 */
import { CONNECTOR_ROWS, MCP_CATALOG } from "@/lib/connectors.generated";

export type SigninKind = "one_click" | "admin_consent" | "key" | "mcp_address";

export type Connector = {
  id: string;
  label: string;
  signin: SigninKind;
  /** The app whose connect flow runs, or `console`. */
  owning_app: string;
  unlocks: string;
  /** True when a built-in app shows the data, so Studio offers no build. */
  built_in_app_shows_data: boolean;
  key_hint: string;
  scope: "org" | "member";
  /**
   * API-5: the one switch of an API connection (an `api:` row only). False
   * while no chat tool reads it. API-4 sets it to true. Absent reads as true.
   */
  chat_reads?: boolean;
};

/** INT-UX (§3.10.3): `oauth` registers the client itself, `oauth_own_app` needs your own app. */
export type McpSignin = "oauth" | "oauth_own_app" | "key";

/** One address of a catalog server, such as a sandbox or a region. */
export type McpVariant = { id: string; label: string; url: string };

/**
 * One MCP server card of the console (`mcp_catalog` of the connector list).
 * It holds no credential. `connector` names a row of the same provider, or "".
 */
export type McpCatalogEntry = {
  /** The server name that the add form fills in. */
  id: string;
  label: string;
  line: string;
  /** Other words that the search matches. */
  aliases: readonly string[];
  /** The vendor domain, for the logo. */
  domain: string;
  connector: string;
  signin: McpSignin;
  /** The first one is the default. */
  variants: readonly McpVariant[];
  /** What the customer turns on first, or "". */
  note: string;
  /** The vendor page that names the URL, and the date that somebody read it. */
  docs_url: string;
  checked: string;
  /** `key` only: the header that carries the token. */
  header?: { name: string; prefix: string; hint: string };
  /**
   * Each customer has an address of its own, so `url` of the variant is empty. The member types
   * the address of the service, and the server is at that host plus `path` (task 7128).
   */
  own_address?: { label: string; placeholder: string; path: string; needs: string };
};

export function mcpCatalog(): readonly McpCatalogEntry[] {
  return MCP_CATALOG;
}

/** False only for a row that says that no chat tool reads it yet (`connector_list.chat_reads`). */
export function chatReads(row: Pick<Connector, "chat_reads">): boolean {
  return row.chat_reads !== false;
}

export function connectorRows(): readonly Connector[] {
  return CONNECTOR_ROWS;
}

export function connector(id: string): Connector | undefined {
  return CONNECTOR_ROWS.find((r) => r.id === id);
}
