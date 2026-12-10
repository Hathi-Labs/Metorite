"use client";

/**
 * "Use your own app" — the company's own OAuth client of one MCP server
 * (WS-54 IN-8e, `integrations_console.md` §3.6.12).
 *
 * A server that refuses registration, such as Salesforce hosted MCP, takes
 * the client that an admin made at the provider. This section of the Connect
 * dialog shows the redirect URI to copy, the client ID and the secret field,
 * and it names the one host that gets the secret. The words are pure
 * functions in `lib/connections.ts` (`ownAppCopy`), with tests.
 *
 * The section draws only when the gateway answers the form, so it draws
 * nothing while `MCP_OAUTH_OWN_CLIENT_ORGS` is off. The secret never comes
 * back from the gateway: a stored one shows as "Stored. Leave empty to keep it."
 */

import { useToast } from "@/components/ui/Toast";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import { Input } from "@/components/ui/Input";

import { ownAppCopy, type McpOAuthClient, type OwnAppInput } from "../lib/connections";
import { Field } from "./AddMcpModal";

export function McpOwnAppFields({
  form,
  value,
  onChange,
  open,
  onOpenChange,
  disabled = false,
}: {
  form: McpOAuthClient;
  value: OwnAppInput;
  onChange: (next: OwnAppInput) => void;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  disabled?: boolean;
}) {
  const toast = useToast();
  const copy = ownAppCopy(form);
  const copyUri = () => {
    void navigator.clipboard
      .writeText(form.redirectUri)
      .then(() => toast.show({ key: "integrations-own-app", variant: "success", title: "Redirect URI copied" }))
      .catch(() => toast.show({ key: "integrations-own-app", variant: "error", title: "Could not copy" }));
  };
  return (
    <CollapsibleSection label={copy.label} icon="KeyRound" open={open} onOpenChange={onOpenChange}>
      <div data-testid="mcp-own-app" className="flex flex-col gap-3 pt-1">
        <p className="text-xs text-muted-foreground">{copy.intro}</p>
        <Field label="Redirect URI">
          <span className="flex items-start gap-2">
            <code
              data-testid="mcp-redirect-uri"
              className="min-w-0 flex-1 select-all break-all rounded-lg border border-border bg-secondary px-3 py-2 font-mono text-xs text-foreground"
            >
              {form.redirectUri}
            </code>
            <Button size="sm" variant="secondary" icon="Copy" onClick={copyUri}>
              Copy
            </Button>
          </span>
        </Field>
        <Field label="Client ID">
          <Input
            value={value.clientId}
            onChange={(e) => onChange({ ...value, clientId: e.target.value })}
            autoComplete="off"
            spellCheck={false}
            disabled={disabled}
            placeholder="Consumer key"
          />
        </Field>
        <Field label="Client secret" hint={copy.goesTo}>
          <Input
            type="password"
            value={value.secret}
            onChange={(e) => onChange({ ...value, secret: e.target.value })}
            autoComplete="off"
            disabled={disabled}
            placeholder={copy.secretPlaceholder}
          />
        </Field>
      </div>
    </CollapsibleSection>
  );
}
