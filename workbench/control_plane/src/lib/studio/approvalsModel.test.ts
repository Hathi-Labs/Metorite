

// CONN-2 (`ai_studio_rows/CONN-2.md`), each run once on 2026-12-31:
//  - `accountPicks` sends no `consent_id`              -> "sends the connection and the consent on screen" fails.
//  - `chosenAccount` takes the first of two            -> "two accounts wait for a choice" fails.
//  - `openNeeds` keeps an approved need                -> "an approved account is not sent again" fails.
//  - `standing` ignores the owner of an account row    -> "the owner and the publisher cannot approve" fails.
describe("the accounts that an app reads with (CONN-2)", () => {
  const acc = (id: string, by = "ada@x.io", sign_in = "account") =>
    ({ connection_id: `id-${id}`, consent_id: `consent-${id}`, connected_by: by, sign_in });
  const need = (state: string, accounts = [acc("1")], provider = "mcp:erp") =>
    ({ provider, label: "ERP server", state, accounts });
  const base = { package_id: "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d", name: "Orders", owner_email: "owen@x.io",
    version: 2, published_by: "pia@x.io", published_at: null, requested_by: "owen@x.io", requested_at: null,
    manifest: {} };

  it("lists the approved versions whose account waits after the pending ones", () => {
    const rows = approvalRows({ approvals: [base], account_approvals: [{ ...base, version: 1 }] });
    expect(rows.map((r) => [r.version, r.account_only === true])).toEqual([[2, false], [1, true]]);
  });
  it("a server with the switch off gives the list as it was", () => {
    expect(approvalRows({ approvals: [base] })).toEqual([base]);
    expect(accountPicks(base, {})).toEqual([]);
    expect(accountBlock(base, {})).toBeNull();
    expect(confirmCopy("approve", base).title).toBe("Approve this version?");
  });
  it("sends the connection and the consent on screen", () => {
    expect(accountPicks({ accounts: [need("new")] }, {}))
      .toEqual([{ provider: "mcp:erp", connection_id: "id-1", consent_id: "consent-1" }]);
  });
  it("a reconnected account asks again", () => {
    expect(accountPicks({ accounts: [need("changed")] }, {})).toHaveLength(1);
    expect(needSentence(need("changed"))).toContain("needs a new one");
  });
  it("an approved account is not sent again", () => {
    expect(accountPicks({ accounts: [need("approved"), need("not_connected", [])] }, {})).toEqual([]);
  });
  it("two accounts wait for a choice", () => {
    const two = { accounts: [need("new", [acc("1"), acc("2", "bo@x.io", "key")])] };
    expect(accountBlock(two, {})).toBe(CHOOSE_BLOCKS_APPROVE);
    expect(accountPicks(two, {})).toEqual([]);
    expect(accountBlock(two, { "mcp:erp": "id-2" })).toBeNull();
    expect(accountPicks(two, { "mcp:erp": "id-2" })[0].consent_id).toBe("consent-2");
  });
  it("an account that nobody connected stops the account approve, and not the version approve", () => {
    const accounts = [need("not_connected", [])];
    expect(accountBlock({ accounts, account_only: true }, {})).toBe(CONNECT_BLOCKS_APPROVE);
    expect(accountBlock({ accounts }, {})).toBeNull();
  });
  it("the owner and the publisher cannot approve the account, and read why", () => {
    const row = { ...base, account_only: true };
    expect(standing(row, "Owen@x.io")).toEqual({ act: false, reason: NO_ACT_OWNER_ACCOUNT });
    expect(standing(row, "pia@x.io")).toEqual({ act: false, reason: NO_ACT_PUBLISHER_ACCOUNT });
    expect(standing(row, "ada@x.io")).toEqual({ act: true });
  });
  it("the dialog names the connection and whose account it is", () => {
    const copy = confirmCopy("approve", { ...base, account_only: true, accounts: [need("new")] });
    expect(copy.confirmLabel).toBe("Approve account");
    expect(copy.body).toContain("ERP server: The account of ada@x.io.");
    const both = confirmCopy("approve", { ...base, accounts: [need("new")] });
    expect(both.title).toBe("Approve this version and its account?");
    expect(both.body).toContain("can then install for the organization");
    expect(confirmCopy("reject", { ...base, accounts: [need("new")] }).title).toBe("Reject this version?");
  });
  it("tells a sign-in from a key, and two accounts of one person apart", () => {
    expect(accountLine(acc("1", "ada@x.io", "key"))).toContain("A key that ada@x.io added");
    const all = [acc("aaaa"), acc("bbbb")];
    expect(new Set(all.map((a) => accountName(a, all))).size).toBe(2);
    expect(accountName(all[0], [all[0]])).toBe("ada@x.io, own sign-in");
  });
  it("says what the approve of the account did", () => {
    expect(doneWords({ ...base, account_only: true }, "approved"))
      .toBe("Orders, version 2: account approved. The app can read with it now.");
    expect(doneWords(base, "approved")).toBe("Orders, version 2: approved.");
  });
});
