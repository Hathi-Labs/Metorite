// LNK-4 (task 3661): the pure rules of the "Pair a local connector" form.
// Spec: integrations_console.md §3.8.4, §3.8.8 and §3.9 (d).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { row } from "./testRows";

import {
  CONNECTOR_NOTICE_PARAGRAPHS,
  CONNECTOR_NOTICE_VERSION,
} from "./connectorNotice";
import {
  accessChoices,
  accessStateOf,
  linkFlagOf,
  linkDownloadOf,
  downloadUrl,
  linkDownloadMacosOf,
  macosDownloadUrl,
  approveBlock,
  countdown,
  editForm,
  isExpired,
  nameClash,
  replaceWarning,
  freeName,
  companiesNote,
  approveBody,
  approveFailure,
  defaultForm,
  reconnectForm,
  BC_KIND,
  formatCode,
  lookupFailure,
  nameProblem,
  normaliseCode,
  parseLookup,
  successLine,
  suggestName,
  isBcKind,
  kindLabel,
  namePlaceholders,
  type Lookup,
  programName,
} from "./connectorPairing";

const LOOKUP: Lookup = {
  kind: "tally",
  machine: "OFFICE-PC",
  version: "0.1.0",
  domain: "acme.in",
  domain_matches: true,
  org_domain: "acme.in",
  source_addr: "203.0.113.9",
  started_at: "2026-12-02T10:00:00+00:00",
  expires_at: "2026-12-02T10:10:00+00:00",
};

describe("the user code", () => {
  it("ignores case, spaces and dashes", () => {
    expect(normaliseCode("abcd-2345")).toBe("ABCD-2345");
    expect(normaliseCode(" abcd 2345 ")).toBe("ABCD-2345");
    expect(normaliseCode("ABCD2345")).toBe("ABCD-2345");
  });
  it("reads O as 0 and I or L as 1, as the server does", () => {
    expect(normaliseCode("OILA-2345")).toBe("011A-2345");
  });
  it("refuses a short code, a U and a symbol", () => {
    expect(normaliseCode("ABC")).toBeNull();
    expect(normaliseCode("ABCU-2345")).toBeNull();
    expect(normaliseCode("ABC!-2345")).toBeNull();
    expect(normaliseCode("")).toBeNull();
  });
  it("shows the dash while the admin types", () => {
    expect(formatCode("abcd23")).toBe("ABCD-23");
    expect(formatCode("abcd")).toBe("ABCD");
  });
});

describe("the answers of the lookup", () => {
  it("maps 404 to a hidden entry", () => {
    expect(lookupFailure(404, null, null).kind).toBe("off");
  });
  it("maps the two 422 codes", () => {
    expect(lookupFailure(422, "wrong_code", null).kind).toBe("wrong");
    expect(lookupFailure(422, "wrong_code", null).text).toMatch(/check the code/i);
    // Task 6758: a code of another server reads as wrong, so say what to check.
    expect(lookupFailure(422, "wrong_code", null).text).toContain("shows the address of Metorite");
    expect(approveFailure(422, { code: "wrong_code" }, null).text).toContain("shows the address of Metorite");
    expect(lookupFailure(422, "malformed_code", null).kind).toBe("malformed");
  });
  it("maps 429 and names the wait from Retry-After", () => {
    const a = lookupFailure(429, "locked", 120);
    expect(a.kind).toBe("locked");
    expect(a.text).toContain("2 minutes");
  });
  it("words the lockout of one org apart from the pause of all orgs", () => {
    const locked = lookupFailure(429, "locked", 60);
    const paused = lookupFailure(429, "paused", 60);
    expect(paused.kind).toBe("paused");
    expect(locked.text).not.toBe(paused.text);
    expect(locked.text).toMatch(/your organization/i);
    expect(paused.text).toMatch(/every organization/i);
  });
  it("maps 429 with no Retry-After", () => {
    expect(lookupFailure(429, "locked", null).text).toMatch(/try again later/i);
  });
  it("maps 503 busy", () => {
    expect(lookupFailure(503, "busy", null).kind).toBe("busy");
  });
  it("parses the lookup and drops a bad shape", () => {
    expect(parseLookup(LOOKUP)).toEqual(LOOKUP);
    expect(parseLookup({ machine: 3 })).toBeNull();
    expect(parseLookup(null)).toBeNull();
  });
  it("keeps the tally release and companies only when the answer has them", () => {
    expect(parseLookup(LOOKUP)?.tally_release).toBeUndefined();
    const more = parseLookup({ ...LOOKUP, tally_release: "6.6.3", companies: ["Acme Ltd"] });
    expect(more?.tally_release).toBe("6.6.3");
    expect(more?.companies).toEqual(["Acme Ltd"]);
  });
});

describe("the name", () => {
  it("follows the server name rule", () => {
    expect(nameProblem("tally-office")).toBeNull();
    expect(nameProblem("Tally")).not.toBeNull();
    expect(nameProblem("a")).not.toBeNull();
    expect(nameProblem("-ab")).not.toBeNull();
    expect(nameProblem("")).not.toBeNull();
  });
  it("suggests a valid name from the machine", () => {
    expect(nameProblem(suggestName("OFFICE-PC"))).toBeNull();
    expect(suggestName("OFFICE-PC")).toBe("tally-office-pc");
    expect(nameProblem(suggestName("!!"))).toBeNull();
  });
  it("suggests bc-<machine> for the Business Central kind (BC-OP-4a)", () => {
    expect(suggestName("OFFICE-PC", "business-central")).toBe("bc-office-pc");
    expect(suggestName("OFFICE-PC", "tally")).toBe("tally-office-pc");
    expect(suggestName("!!", "business-central")).toBe("bc");
    expect(nameProblem(suggestName("!!", "business-central"))).toBeNull();
    expect(defaultForm("a@x.in", "OFFICE-PC", "on", "business-central").name).toBe("bc-office-pc");
  });
});

describe("the kind of program (BC-OP-4a)", () => {
  it("names the Tally kind in words", () => {
    expect(kindLabel("tally")).toBe("TallyPrime");
    expect(kindLabel(" TALLY ")).toBe("TallyPrime");
  });
  it("names the Business Central kind in words", () => {
    expect(kindLabel("business-central")).toBe("Business Central (on-premises)");
    expect(kindLabel(" Business-Central ")).toBe("Business Central (on-premises)");
  });
  it("keeps an unknown kind as the server sent it", () => {
    expect(kindLabel("sap")).toBe("sap");
    expect(kindLabel(undefined)).toBe("");
  });
  it("knows the BC kind only by its exact value, in any case", () => {
    expect(isBcKind("business-central")).toBe(true);
    expect(isBcKind("tally")).toBe(false);
    expect(isBcKind(null)).toBe(false);
  });
  it("gives the placeholders of the kind", () => {
    expect(namePlaceholders("business-central")).toEqual({ name: "bc-office", label: "Office BC" });
    expect(namePlaceholders("tally")).toEqual({ name: "tally-office", label: "Office Tally" });
  });
});

describe("who may use it", () => {
  it("offers Only these people first when the access rules are on", () => {
    const c = accessChoices("on");
    expect(c[0].value).toBe("chosen");
    expect(c[0].label).toBe("Only these people");
    expect(c.map((x) => x.value)).toEqual(["chosen", "admins", "everyone"]);
  });
  it("offers only Everyone in an org off INTEGRATION_ACCESS_ORGS (§3.9 d)", () => {
    expect(accessChoices("off").map((x) => x.value)).toEqual(["everyone"]);
  });
  it("offers Admins only and Everyone when the admin lacks admin:access:manage", () => {
    expect(accessChoices("no_manage").map((x) => x.value)).toEqual(["admins", "everyone"]);
    expect(defaultForm("d@a.in", "PC", "no_manage").mode).toBe("admins");
  });
  it("starts with Only these people and the approving admin chosen", () => {
    const f = defaultForm("Dana@Acme.in", "OFFICE-PC", "on");
    expect(f.mode).toBe("chosen");
    expect(f.people).toEqual(["dana@acme.in"]);
    expect(f.accepted).toBe(false);
    expect(f.confirmOther).toBe(false);
  });
  it("starts with Everyone when the rules are off", () => {
    expect(defaultForm("d@a.in", "PC", "off").mode).toBe("everyone");
  });
});

describe("the approve gate", () => {
  const ready = () => ({ ...defaultForm("d@a.in", "PC", "on"), name: "tally-pc", accepted: true });
  it("is disabled until the notice is accepted", () => {
    expect(approveBlock({ ...ready(), accepted: false }, LOOKUP, "on")).toBe("notice");
    expect(approveBlock(ready(), LOOKUP, "on")).toBeNull();
  });
  it("needs a second confirm when the domain differs", () => {
    const other = { ...LOOKUP, domain_matches: false, org_domain: "beta.in" };
    expect(approveBlock(ready(), other, "on")).toBe("other_domain");
    expect(approveBlock({ ...ready(), confirmOther: true }, other, "on")).toBeNull();
  });
  it("needs a valid name", () => {
    expect(approveBlock({ ...ready(), name: "Bad Name" }, LOOKUP, "on")).toBe("name");
  });
  it("needs at least one person for Only these people", () => {
    expect(approveBlock({ ...ready(), people: [], groups: [] }, LOOKUP, "on")).toBe("nobody");
  });
});

describe("the approve payload", () => {
  it("sends the code, the name, the access, the notice version and the second confirm", () => {
    const form = {
      ...defaultForm("d@a.in", "PC", "on"),
      name: "tally-pc",
      label: " Office Tally ",
      accepted: true,
      groups: ["finance"],
    };
    expect(approveBody("abcd-2345", form)).toEqual({
      user_code: "ABCD-2345",
      name: "tally-pc",
      label: "Office Tally",
      access: { mode: "chosen", people: ["d@a.in"], groups: ["finance"] },
      notice_version: CONNECTOR_NOTICE_VERSION,
      confirm_other_domain: false,
    });
  });
  it("sends no names for Everyone and no empty label", () => {
    const form = { ...defaultForm("d@a.in", "PC", "off"), name: "tally-pc", accepted: true };
    const b = approveBody("ABCD2345", form);
    expect(b.access).toEqual({ mode: "everyone", people: [], groups: [] });
    expect(b).not.toHaveProperty("label");
    expect(b.notice_version).toBe(CONNECTOR_NOTICE_VERSION);
  });
});

describe("the answers of the approve", () => {
  it("409 notice_changed never hands back a version the bundle does not hold", () => {
    const a = approveFailure(409, { code: "notice_changed", notice_version: "v9" }, null);
    expect(a.kind).toBe("notice_changed");
    expect(a).not.toHaveProperty("noticeVersion");
    expect(a.text).toMatch(/reload the page/i);
  });
  it("409 name_taken and domain_mismatch", () => {
    expect(approveFailure(409, { code: "name_taken" }, null).kind).toBe("name_taken");
    const d = approveFailure(409, { code: "domain_mismatch", org_domain: "beta.in", domain: "x.in" }, null);
    expect(d.kind).toBe("domain_mismatch");
    expect(d.orgDomain).toBe("beta.in");
    expect(d.domain).toBe("x.in");
    expect(d.text).toContain("beta.in");
  });
  it("422 bad_name", () => {
    expect(approveFailure(422, { code: "bad_name" }, null).kind).toBe("bad_name");
  });
  it("403 access_manage_needed for Everyone says that a stored rule would clear", () => {
    const a = approveFailure(403, { code: "access_manage_needed", permission: "admin:access:manage" }, null, "everyone");
    expect(a.text).toMatch(/stored rule/i);
    expect(a.text).toContain("admin:access:manage");
    const b = approveFailure(403, { code: "access_manage_needed", permission: "admin:access:manage" }, null, "chosen");
    expect(b.text).not.toBe(a.text);
  });
  it("403 access_manage_needed names the permission and who can open it", () => {
    const a = approveFailure(403, { code: "access_manage_needed", permission: "admin:access:manage" }, null);
    expect(a.kind).toBe("access_manage_needed");
    expect(a.text).toContain("admin:access:manage");
    expect(a.text).toMatch(/admin who holds it/i);
  });
  it("429, 503 and the wrong code reuse the lookup words", () => {
    expect(approveFailure(429, { code: "locked" }, 60).kind).toBe("locked");
    expect(approveFailure(503, { code: "busy" }, null).kind).toBe("busy");
    expect(approveFailure(422, { code: "wrong_code" }, null).kind).toBe("wrong");
  });
  it("approves with the notice version of the bundle only", () => {
    const form = { ...defaultForm("d@a.in", "PC", "on"), name: "tally-pc", accepted: true };
    expect(approveBody("ABCD2345", form).notice_version).toBe(CONNECTOR_NOTICE_VERSION);
  });
  it("names the machine on success", () => {
    expect(successLine("OFFICE-PC")).toBe("Waiting for OFFICE-PC. Confirm the connection on that computer.");
  });
});

describe("the data notice", () => {
  it("is one slot, marked as a draft in its file", () => {
    const src = readFileSync(join(__dirname, "connectorNotice.ts"), "utf-8");
    expect(src).toMatch(/DRAFT/);
    expect(src).toMatch(/LNK-Q2/);
    expect(CONNECTOR_NOTICE_PARAGRAPHS.length).toBeGreaterThan(0);
  });
  it("sends the version that the server holds", () => {
    const py = readFileSync(
      join(__dirname, "../../../../../../packages/acb_auth/acb_auth/connector_pairing.py"),
      "utf-8",
    );
    const m = py.match(/DATA_NOTICE_VERSION\s*=\s*"([^"]+)"/);
    expect(m?.[1]).toBe(CONNECTOR_NOTICE_VERSION);
  });
});

describe("a name that exists already", () => {
  const rows = [
    row({ kind: "mcp", id: "mcp:tally-office", detail: { name: "tally-office", transport: "link", machine: "OFFICE-PC" } }),
    row({ kind: "mcp", id: "mcp:brave", detail: { name: "brave", transport: "http-sse" } }),
  ];
  it("finds a link row, a URL row and no row", () => {
    expect(nameClash("tally-office", rows)).toEqual({ kind: "link", machine: "OFFICE-PC" });
    expect(nameClash("brave", rows)).toEqual({ kind: "url" });
    expect(nameClash("fresh", rows)).toEqual({ kind: "none" });
  });
  it("asks to replace the old computer with the new one", () => {
    expect(replaceWarning({ kind: "link", machine: "OFFICE-PC" }, "tally-office", "NEW-PC")).toBe(
      `Replace OFFICE-PC with NEW-PC? The ${programName()} on OFFICE-PC stops until you connect it again. ` +
        "This form sets who may use it again.",
    );
    expect(replaceWarning({ kind: "link", machine: "" }, "tally-office", "NEW-PC")).toContain(
      "Replace tally-office with NEW-PC?",
    );
  });
  it("suggests a free name for another office", () => {
    expect(freeName("tally-office", rows)).toBe("tally-office-2");
    expect(freeName("fresh", rows)).toBe("fresh");
    const more = [...rows, row({ kind: "mcp", id: "mcp:tally-office-2", detail: { name: "tally-office-2", transport: "link" } })];
    expect(freeName("tally-office", more)).toBe("tally-office-3");
    expect(freeName("tally-office", null)).toBe("tally-office");
  });
  it("says where the companies change", () => {
    expect(companiesNote()).toContain("http://127.0.0.1:8765/setup");
    expect(companiesNote()).toContain("Choose the companies there.");
  });
  it("names the program with programName() (LCJ-2c)", () => {
    expect(companiesNote()).toContain(`The ${programName()} on that computer`);
    expect(companiesNote()).not.toMatch(/\b[Pp]rogram\b|\bconnector\b|\b[Mm]achine\b/);
  });
  const ready = () => ({ ...defaultForm("d@a.in", "PC", "on"), name: "tally-office", accepted: true });
  it("needs a confirm tick to replace a link row", () => {
    const clash = nameClash("tally-office", rows);
    expect(approveBlock(ready(), LOOKUP, "on", { clash })).toBe("replace");
    expect(approveBlock({ ...ready(), confirmReplace: true }, LOOKUP, "on", { clash })).toBeNull();
  });
  it("blocks a URL row before any request", () => {
    expect(approveBlock(ready(), LOOKUP, "on", { clash: { kind: "url" } })).toBe("name_url");
  });
});

describe("the life of the code", () => {
  const at = (iso: string) => Date.parse(iso);
  it("is expired at expires_at", () => {
    expect(isExpired(LOOKUP, at("2026-12-02T10:09:59Z"))).toBe(false);
    expect(isExpired(LOOKUP, at("2026-12-02T10:10:00Z"))).toBe(true);
  });
  it("counts down as m:ss and says null after the end", () => {
    expect(countdown(LOOKUP, at("2026-12-02T10:07:00Z"))).toBe("3:00");
    expect(countdown(LOOKUP, at("2026-12-02T10:09:55Z"))).toBe("0:05");
    expect(countdown(LOOKUP, at("2026-12-02T10:10:01Z"))).toBeNull();
  });
  it("blocks Approve after the end, and keeps every pick", () => {
    const form = { ...defaultForm("d@a.in", "PC", "on"), name: "tally-pc", accepted: true, groups: ["fin"] };
    expect(approveBlock(form, LOOKUP, "on", { expired: true })).toBe("expired");
    expect(form.groups).toEqual(["fin"]);
  });
  it("blocks Approve while the notice text is stale", () => {
    const form = { ...defaultForm("d@a.in", "PC", "on"), name: "tally-pc", accepted: true };
    expect(approveBlock(form, LOOKUP, "on", { noticeStale: true })).toBe("notice_stale");
  });
});

describe("the two server signals", () => {
  it("reads the access answer by its status, and a failure is not Everyone", () => {
    expect(accessStateOf(200)).toBe("on");
    expect(accessStateOf(404)).toBe("off");
    expect(accessStateOf(403)).toBe("no_manage");
    expect(accessStateOf(500)).toBeNull();
    expect(accessStateOf(502)).toBeNull();
  });
  it("reads the flag only when it is the boolean true", () => {
    expect(linkFlagOf({ connections: [], link_connectors: true })).toBe(true);
    expect(linkFlagOf({ connections: [], link_connectors: false })).toBe(false);
    expect(linkFlagOf({ connections: [], link_connectors: "true" })).toBe(false);
    expect(linkFlagOf({ connections: [] })).toBe(false);
    expect(linkFlagOf(null)).toBe(false);
  });
});

describe("the download signal and address (LNK-5)", () => {
  it("reads the signal only when it is the boolean true", () => {
    expect(linkDownloadOf({ connections: [], link_download: true })).toBe(true);
    expect(linkDownloadOf({ connections: [], link_download: false })).toBe(false);
    expect(linkDownloadOf({ connections: [], link_download: "true" })).toBe(false);
    expect(linkDownloadOf({ connections: [] })).toBe(false);
    expect(linkDownloadOf(null)).toBe(false);
  });
  it("builds the address on the public host of the link door", () => {
    const b = { key: "metorite", mcp_host: "mcp.example.test" } as Parameters<typeof downloadUrl>[0];
    expect(downloadUrl(b)).toBe("https://mcp.example.test/connectors/download/installer");
  });
  it("reads the second boolean of the connections read", () => {
    expect(linkDownloadMacosOf({ link_download_macos: true })).toBe(true);
    expect(linkDownloadMacosOf({ link_download_macos: "true" })).toBe(false);
    expect(linkDownloadMacosOf({ link_download: true })).toBe(false);
    expect(linkDownloadMacosOf(null)).toBe(false);
  });
  it("drops a query or a hash from the macOS address", () => {
    expect(macosDownloadUrl("https://h.test/connectors/download/installer?x=1#y")).toBe("https://h.test/connectors/download/installer-macos");
  });
  it("builds the macOS address beside the Windows one", () => {
    const b = { key: "metorite", mcp_host: "mcp.example.test" } as Parameters<typeof downloadUrl>[0];
    expect(macosDownloadUrl(downloadUrl(b) as string)).toBe("https://mcp.example.test/connectors/download/installer-macos");
  });
  it("gives no address when the brand has no public host", () => {
    const b = { key: "aroh", mcp_host: "" } as Parameters<typeof downloadUrl>[0];
    expect(downloadUrl(b)).toBeNull();
  });
  it("keeps the product name out of the code of the lib", () => {
    const text = readFileSync(join(__dirname, "connectorPairing.ts"), "utf-8");
    const code = text.split("\n").filter((l) => !/^\s*(\/\/|\*|\/\*)/.test(l)).join("\n");
    expect(code).not.toMatch(/https?:\/\/[a-z.]*metorite/i);
  });
});

describe("the replace tick", () => {
  const base = { ...defaultForm("d@a.in", "PC", "on"), name: "tally-office", confirmReplace: true };
  it("is cleared when the name changes", () => {
    expect(editForm(base, { name: "tally-other" }).confirmReplace).toBe(false);
  });
  it("stays when another field changes", () => {
    expect(editForm(base, { label: "Office" }).confirmReplace).toBe(true);
    expect(editForm(base, { name: "tally-office" }).confirmReplace).toBe(true);
  });
});

describe("a connection list that could not be read", () => {
  it("blocks Approve, so a name clash cannot hide", () => {
    const form = { ...defaultForm("d@a.in", "PC", "on"), name: "tally-pc", accepted: true };
    expect(approveBlock(form, LOOKUP, "on", { rowsUnknown: true })).toBe("rows_unknown");
    expect(approveBlock(form, LOOKUP, "on", {})).toBeNull();
  });
});

describe("LCJ-5: the form of Connect again", () => {
  const base = defaultForm("dana@acme.in", "NEW-PC", "on", "tally");
  const linkRow = row({
    id: "mcp:tally-main",
    kind: "mcp",
    provider: "mcp:tally-main",
    label: "Tally main office",
    detail: { name: "tally-main", transport: "link", connector_kind: "tally", machine: "OLD-PC" },
  });
  it("starts on the name and label of the row that pairs again, so no second row is made", () => {
    const f = reconnectForm(base, [linkRow], "tally-main", "tally");
    expect(f.name).toBe("tally-main");
    expect(f.label).toBe("Tally main office");
    // The approval replaces that row only after the admin ticks the replace confirmation.
    expect(nameClash(f.name, [linkRow]).kind).toBe("link");
    expect(f.confirmReplace).toBe(false);
    expect({ ...f, name: base.name, label: base.label }).toEqual(base);
  });
  it("keeps the suggested form for a new link, or a name that no row holds", () => {
    expect(reconnectForm(base, [linkRow], null, "tally")).toEqual(base);
    expect(reconnectForm(base, [linkRow], "other", "tally")).toEqual(base);
    expect(reconnectForm(base, null, "tally-main", "tally")).toEqual(base);
  });
  it("keeps the suggested form for a URL row of that name", () => {
    const urlRow = { ...linkRow, detail: { name: "tally-main", transport: "http" } };
    expect(reconnectForm(base, [urlRow], "tally-main", "tally")).toEqual(base);
  });
  it("keeps the suggested form when the code is of the other product", () => {
    expect(reconnectForm(base, [linkRow], "tally-main", BC_KIND)).toEqual(base);
  });
});
