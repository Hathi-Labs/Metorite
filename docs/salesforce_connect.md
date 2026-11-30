# Connect Salesforce to Metorite

One page for the admin. You need about 30 minutes, and most of it is a wait at
Salesforce. Sources: the Salesforce `forcedotcom/mcp-hosted` wiki (read
2026-11-30). The specs are `integrations_console.md` §3.6.12 (MCP) and
`api_connections.md` §2.13 (API).

**Before step 1.** The two Salesforce paths are off until the owner turns them
on for your organization. The switches are `MCP_OAUTH_ENABLED` and
`MCP_OAUTH_OWN_CLIENT_ORGS` for MCP, and `API_CONNECTIONS_ORGS` for the API.

## 1. Get a free org

1. Open <https://developer.salesforce.com/signup> and sign up for a
   **Developer Edition**. Confirm the email.
2. Sign in. In **Setup**, search for **My Domain**. Copy the **Current My
   Domain URL**, such as `acme-dev-ed.develop.my.salesforce.com`.

## 2. MCP: make the app

1. In **Setup**, search for **External Client App Manager**. Click **New
   External Client App**. Name it `Metorite MCP`. Keep the distribution
   **Local**.
2. Turn on **Enable OAuth**.
3. **Callback URL:** `https://app.metorite.com/api/integrations/mcp/oauth/callback`.
   Metorite also shows this address in its Connect window. Copy it from there
   if your address differs.
4. **OAuth scopes:** add **Access Salesforce hosted MCP servers** (`mcp_api`)
   and `Perform requests at any time` (`refresh_token`).
5. **Security:** turn on **Require Proof Key for Code Exchange (PKCE)** and
   **Issue JWT-based access tokens for named users**. Turn on **Require Secret
   for Web Server Flow** and **Require Secret for Refresh Token Flow**. Turn
   off each **Flow Enablement** box.
6. Save. Open the app, then **Settings**, then **OAuth Settings**. Copy the
   **Consumer Key** and the **Consumer Secret**.

Salesforce can take 30 minutes to start a new app.

## 3. MCP: turn on a server

1. In **Setup**, open **API Catalog**, then **MCP Servers**.
2. Open **sobject-reads** (read only) and click **Activate**. Wait 2 minutes.
3. If the list has no MCP servers, ask Salesforce Support for the `MCPService`
   permission.

## 4. MCP: connect in Metorite

1. Open **Integrations**. Click **Add**, then **Another system**.
2. **Name:** `salesforce`. **URL:**
   `https://api.salesforce.com/platform/mcp/v1/platform/sobject-reads`.
   For a sandbox, use `…/platform/mcp/v1/sandbox/platform/sobject-reads`.
3. Open the new row and click **Connect**. Under **Use your own app**, paste the
   Consumer Key and the Consumer Secret.
4. Click **Open the sign-in**. Sign in to Salesforce and click **Allow**.
5. Back in Metorite, the row says **Acts as** your address. Click **Test**.

The connection acts as you. The agents of every member in your organization
use it. For write access later, activate **sobject-all** and add a second row
with its URL.

## 5. API: make a second app

1. Make one more External Client App, named `Metorite API`, and turn on
   **Enable OAuth**. Salesforce asks for a callback URL. Use the same address.
2. **OAuth scopes:** add `Manage user data via APIs` (`api`).
3. **Flow Enablement:** turn on **Enable Client Credentials Flow**.
4. Save. Open the app's **Policies** tab. Turn on the same flow there, and set
   **Run As** to a user. The connection reads what this user can read.
5. Copy the Consumer Key and the Consumer Secret.

## 6. API: connect in Metorite

1. Open **Integrations**, then **API keys**, then **Connect an API**.
2. Pick **Salesforce**. Paste your My Domain, the key and the secret.
3. Click **Connect**. Metorite reads one recent record to test it.

The chat cannot use an API connection yet (task 3790). The chat uses the MCP
connection of step 4 now.

## If it fails

| You see | Do this |
|---|---|
| `invalid_client_id` | Wait 30 minutes after you make the app. Check that you copied the whole key |
| "Server definition not found", or 404 on Test | Activate the server (step 3). Else use `…/v1/d/<your-domain-name>/develop/platform/sobject-reads` |
| `invalid_grant` on the API connect | Set **Run As** on the **Policies** tab (step 5) |
| `unsupported_grant_type` | Turn on the client credentials flow in both places (step 5) |
| "This server needs the client secret of your app" | Paste the Consumer Secret too (step 4). Salesforce does not send the sign-in check that a client with no secret needs |
| "The sign-in of this server changed" | The URL or the Salesforce sign-in data changed. Check the row URL. Else disconnect the row and connect it again |
