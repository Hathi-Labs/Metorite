# Connect Salesforce to Metorite

One page for the admin. You need about 30 minutes, and most of it is a wait at
Salesforce. Sources: the Salesforce `forcedotcom/mcp-hosted` wiki (read
2026-11-30). The specs are `integrations_console.md` §3.6.12 (MCP) and
`api_connections.md` §2.13 (API).

## Before step 1

- You need the right to manage integrations. The Admin role holds it. Without
  it, Metorite shows no **Add** or **Connect** button.
- The two Salesforce paths work only after the owner turns on their switches.

| Path | Switch | Scope |
|---|---|---|
| MCP | `MCP_OAUTH_ENABLED` | All organizations. The owner restarts the gateway after a change |
| MCP | `MCP_OAUTH_OWN_CLIENT_ORGS` | Your organization on the list |
| MCP | `MAF_MCP_ORGS` | Your organization on the list. Without it, the chat gets no Salesforce tools |
| API | `API_CONNECTIONS_ORGS` | Your organization on the list |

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
   On another Metorite address, put that address before `/api`. Step 4 shows the
   exact value as **Redirect URI**.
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

1. Open **Integrations**. Click **Add**, then **MCP server**. On a phone, tap
   the **Add** tab.
2. **Name:** `salesforce`. **URL:**
   `https://api.salesforce.com/platform/mcp/v1/platform/sobject-reads`.
   For a sandbox, use `…/platform/mcp/v1/sandbox/platform/sobject-reads`.
3. Leave the two auth header fields empty. A row with a stored header gets no
   **Connect** button. Keep **Agent scope** as `*`. Click **Add server**.
4. Open the new row and click **Connect**. Open **Use your own app**.
5. Compare **Redirect URI** with the callback URL in Salesforce (step 2).
6. Paste the Consumer Key in **Client ID**. Paste the Consumer Secret in
   **Client secret**.
7. Click **Open the sign-in**. Sign in to Salesforce and click **Allow**. Finish
   in 10 minutes, in the same browser.
8. Back in Metorite, the row says **Acts as** your Metorite email at
   `api.salesforce.com`. Click **Test**. It says how many tools the server has.

The connection acts as the Salesforce user who signed in. The agents of every
member in your organization can use it. Access rules and the agent scope can
narrow that.

**Write access.** By default, each tool runs with no approval card. So every
member can change data as that user.

To add write access, activate **sobject-all**. Add a second row named
`salesforce-write` with its URL. Tick **Always ask before any tool runs**. Then
connect that row from step 4.4.

## 5. API: make a second app

1. Make one more External Client App, named `Metorite API`, and turn on
   **Enable OAuth**. Salesforce asks for a callback URL. Metorite does not use
   it on this path, so the address from step 2 is enough.
2. **OAuth scopes:** add `Manage user data via APIs` (`api`).
3. **Flow Enablement:** turn on **Enable Client Credentials Flow**.
4. Save. Open the app's **Policies** tab. Turn on the same flow there, and set
   **Run As** to a user. The connection reads what this user can read.
5. Copy the Consumer Key and the Consumer Secret.

## 6. API: connect in Metorite

1. Open **Integrations**, then **API keys**, then the **Connect an API** tile.
2. In the **Salesforce** row, click **Connect**.
3. Fill **My Domain**, **Consumer key** and **Consumer secret**. Paste the key
   and the secret with no spaces.
4. Click **Connect Salesforce**. Metorite asks for one recent record to test the
   sign-in.

**My Domain.** Type it in lower case. It ends in `.my.salesforce.com`. One
`https://` at the start and one `/` at the end are fine. Metorite refuses a path,
`http://`, `.lightning.force.com` and `.my.salesforce-setup.com`.

**What it can read.** Five reads: recent records, a one-word search, one record
by its ID, the list views and the rows of a view. It writes nothing and runs no
SOQL. No screen runs these reads yet.
 The chat cannot use an API connection yet
(task 3790). The chat uses the MCP connection of step 4.

## If it fails

### MCP

| You see | Do this |
|---|---|
| No **Connect** button on the row | Check that the auth header fields were empty. Ask the owner for the switches (see **Before step 1**) |
| No **Use your own app** section in the Connect window | Ask the owner for the switches (see **Before step 1**) |
| "This server refused the registration of Metorite. It needs your company's own app." | Fill **Use your own app** (step 4.6). If the section is missing, ask the owner for the switches |
| "This server needs the client secret of your app" | Paste the Consumer Secret too (step 4.6). Salesforce does not send the sign-in check that a client with no secret needs |
| `invalid_client_id` on the Salesforce page, or "The sign-in did not finish. Nothing was saved." | Wait 30 minutes after you make the app. Check the key, the secret and the callback URL |
| "The sign-in was cancelled at the provider." | Start again, and click **Allow** |
| "The sign-in expired or came from another session. Try again." | Start again. Finish in 10 minutes, in the same browser |
| "The address answered, but not as an MCP server. Check the URL." on **Test** | Activate the server (step 3). Else try the second URL form below |
| "The server refused the stored header or sign-in." or "The sign-in to this server has expired. Connect it again." | Open the row and click **Reconnect**. On a row that never signed in, click **Connect** (step 4.4) |
| "The sign-in of this server changed" | Check the row URL. Else click **Disconnect**, then **Remove**. Add the row again (step 4) and paste both keys |

**The second URL form** comes from Salesforce, and nothing here tests it:
`…/v1/d/<your-domain-name>/develop/platform/sobject-reads`. You cannot change
the URL of a signed-in row. Click **Disconnect**, then **Remove**. Add the row
again.

### API

| You see | Do this |
|---|---|
| The tile reads **Add API**, not **Connect an API** | Ask the owner for the switch (see **Before step 1**) |
| "Salesforce refused the consumer key or the secret..." | Check both values. Turn on the client credentials flow in both places. Set **Run As** on the **Policies** tab (step 5) |
| "Metorite cannot reach Salesforce now. Nothing was saved. Try again." | Check My Domain. Turn on the client credentials flow in both places (step 5). Try again |
| "This is not a My Domain that ends in .my.salesforce.com..." or "Your My Domain ends in .my.salesforce.com..." | Copy My Domain from **Setup** again, in lower case |
| "Salesforce answered from another host. Check your My Domain. Nothing was saved." | Copy My Domain from **Setup** again |
| "The Run As user cannot read records, so nothing was saved. Give that user API access and try again." | Give the **Run As** user API access |
| "Paste the consumer key of the app. It has no spaces." | Paste the key again with no spaces |
