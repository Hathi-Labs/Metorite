// The minted organization key, read out of a provision response.
//
// 🔴 **A customer with no `cc_live_` key cannot be served AT ALL**, and
// `hathi-labs-llp` ran for weeks that way because minting was a separate act
// somebody had to remember. Provisioning mints it now, and the secret exists
// in exactly one place: the create response. If this parse is wrong, the key
// is gone and the customer is dark.

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  alreadyThere,
  madeTitle,
  mayProvision,
  mintedKeyFrom,
  provisionBothPlanes,
  readProvisionForm,
  refusalWordsOf,
  tenantOutcomeFrom,
  UNREADABLE,
} from "./provision";

const SRC = join(__dirname, "..");
const KEY_ONCE = readFileSync(join(SRC, "app", "KeyOnce.tsx"), "utf8");
const COMPONENT = readFileSync(join(SRC, "app", "NewCustomer.tsx"), "utf8");

// ⚠️ **Deliberately LOW ENTROPY, and the word "notarealsecret" is the point.**
// The first draft of this file used a random-looking secret and gitleaks
// failed the PR on it — correctly. A fixture that looks like a credential
// teaches the secret gate to be ignored, which is the failure that matters
// more than this test does. `usage.test.ts` set this idiom.
const KEY = {
  prefix: "cc_live_fixture",
  token: "cc_live_fixture_notarealsecret",
};

describe("mintedKeyFrom", () => {
  it("reads the key a fresh create returns", () => {
    const body = JSON.stringify({ organization_id: "x", slug: "s", key: KEY });
    expect(mintedKeyFrom(body)).toEqual(KEY);
  });

  it("⚠️ answers null for a RE-create, which carries no key and is not an error", () => {
    // The Console guards the mint on a live key already existing — that guard
    // is what stops a retried form issuing a pile of credentials. The caller
    // must render the success panel with no key section, never a failure.
    expect(mintedKeyFrom(JSON.stringify({ organization_id: "x", slug: "s" }))).toBe(
      null,
    );
  });

  it("does not throw on a body that is not JSON at all", () => {
    // ⚠️ submit() renders a success panel around this. An exception here would
    // replace a customer that WAS created with a blank screen.
    expect(mintedKeyFrom("<html>502 Bad Gateway</html>")).toBe(null);
    expect(mintedKeyFrom("")).toBe(null);
  });

  it("treats HALF a key as no key", () => {
    // A token with no prefix cannot be named in the key list, the revoke call
    // or the audit trail. Showing it would invite the operator to save a
    // credential they can never revoke.
    expect(mintedKeyFrom(JSON.stringify({ key: { token: KEY.token } }))).toBe(null);
    expect(mintedKeyFrom(JSON.stringify({ key: { prefix: KEY.prefix } }))).toBe(null);
  });

  it("rejects an EMPTY string half, which JSON.parse is happy with", () => {
    expect(mintedKeyFrom(JSON.stringify({ key: { prefix: "", token: "t" } }))).toBe(
      null,
    );
    expect(mintedKeyFrom(JSON.stringify({ key: { prefix: "p", token: "" } }))).toBe(
      null,
    );
  });

  it("rejects a non-object body and a null key", () => {
    expect(mintedKeyFrom("null")).toBe(null);
    expect(mintedKeyFrom("42")).toBe(null);
    expect(mintedKeyFrom(JSON.stringify({ key: null }))).toBe(null);
    expect(mintedKeyFrom(JSON.stringify({ key: "cc_live_x" }))).toBe(null);
  });
});

describe("the create screen SHOWS the key it was handed", () => {
  it("renders the token", () => {
    // Parsing it and never drawing it is the same outcome as not parsing it.
    expect(COMPONENT).toContain("<KeyOnce token={minted.token} />");
    expect(KEY_ONCE).toContain("{token}");
  });

  it("warns that it is shown once", () => {
    // Only the hash is stored. An operator who navigates away without copying
    // has to revoke and mint again, so the screen has to say so BEFORE they do.
    expect(KEY_ONCE).toContain("Copy it now. It never shows again.");
    // Escape asks first, so a slip never loses the only copy.
    expect(COMPONENT).toContain("dirty={minted !== null}");
  });

  it("⚠️ uses the SAME part as the new key of a customer", () => {
    // One look, one vocabulary (DESIGN_SYSTEM.md). A second secret-display
    // style would be a parallel seam for an act that already has one.
    const keys = readFileSync(join(SRC, "app", "customers", "[slug]", "Keys.tsx"), "utf8");
    expect(keys).toContain("<KeyOnce token={token} />");
    expect(keys).toContain("dirty");
  });

  it("names where the key has to GO", () => {
    // A secret with no instruction is a secret that gets pasted nowhere.
    expect(KEY_ONCE).toContain("It goes on their server.");
  });

  it("🔴 keeps the key out of the address, the log and the browser stores", () => {
    for (const src of [KEY_ONCE, COMPONENT]) {
      expect(src).not.toMatch(/localStorage|sessionStorage|console\.|location|document\.cookie/);
    }
  });
});

// ── SGN-8 (task 6621): one create, both planes ──────────────────────────────

describe("the flag OPERATOR_PROVISION_BOTH_PLANES", () => {
  const on = (v?: string) => provisionBothPlanes({ OPERATOR_PROVISION_BOTH_PLANES: v });

  it("is OFF when unset, empty, or any word that is not an on-word", () => {
    for (const v of [undefined, "", "0", "false", "off", "no", "2", "enabled"]) {
      expect(on(v), String(v)).toBe(false);
    }
  });

  it("is on for the same words as the other flags of this app", () => {
    for (const v of ["1", "true", "TRUE", "yes", " on "]) expect(on(v), v).toBe(true);
  });
});

describe("readProvisionForm", () => {
  const GOOD = {
    slug: " acme ",
    name: " Acme ",
    owner_email: " ana@acme.test ",
    deployment_label: " gateway ",
  };

  it("trims the four fields that both planes need", () => {
    expect(readProvisionForm(GOOD)).toEqual({
      ok: true,
      form: {
        slug: "acme",
        name: "Acme",
        owner_email: "ana@acme.test",
        deployment_label: "gateway",
      },
    });
  });

  it("refuses a missing or a bad field, because the slug goes in a URL path", () => {
    for (const bad of [
      null,
      "text",
      { ...GOOD, slug: "" },
      { ...GOOD, slug: "../orgs" },
      { ...GOOD, slug: "Acme" },
      { ...GOOD, slug: "admin" },
      { ...GOOD, name: "  " },
      { ...GOOD, owner_email: "ana" },
      { ...GOOD, deployment_label: 7 },
    ]) {
      expect(readProvisionForm(bad).ok, JSON.stringify(bad)).toBe(false);
    }
  });
});

describe("mayProvision asks for the editor rank", () => {
  it("admits editor, admin and the break-glass token, and nobody below", () => {
    const at = (role: string | null) =>
      mayProvision({ method: "session", actor: "op@x.test", role });
    expect(at("editor")).toBe(null);
    expect(at("admin")).toBe(null);
    expect(mayProvision({ method: "breakglass", actor: null, role: null })).toBe(null);
    for (const role of ["viewer", "nonsense", null]) expect(at(role)).toContain("editor");
  });
});

describe("the app's half of the answer", () => {
  const of = (tenant: unknown) => tenantOutcomeFrom(JSON.stringify({ slug: "s", tenant }));

  it("reads the state and the reason", () => {
    expect(of({ state: "made" })).toEqual({ state: "made" });
    expect(of({ state: "pending", reason: "Later." })).toEqual({
      state: "pending",
      reason: "Later.",
    });
  });

  it("answers null for the flag-off body and for a shape it does not know", () => {
    for (const odd of [undefined, null, "made", {}, { state: "done" }]) {
      expect(of(odd), JSON.stringify(odd)).toBe(null);
    }
    expect(tenantOutcomeFrom("not json")).toBe(null);
  });

  it("knows a repeat from `created`, or from an older answer with no key", () => {
    const key = { prefix: "cc_live_a", token: "notarealsecret" };
    const title = (v: unknown) => madeTitle(JSON.stringify(v));
    expect(alreadyThere('{"created":false}')).toBe(true);
    expect(alreadyThere('{"created":true,"slug":"a"}')).toBe(false);
    expect(alreadyThere("{}")).toBe(false);
    expect(title({ created: true, slug: "a" })).toBe("Customer created");
    expect(title({ created: false, slug: "a", key })).toBe("Already a customer");
    // An older Console says no `created` (task 7014).
    expect(title({ slug: "a" })).toBe("Already a customer");
    expect(title({ slug: "a", key })).toBe("Customer saved");
    expect(madeTitle("<html>")).toBe("Customer saved");
  });
});

describe("refusalWordsOf", () => {
  it("finds the words in each shape that a refusal comes in", () => {
    const said = (v: unknown) => refusalWordsOf(JSON.stringify(v));
    expect(said({ detail: "unknown label" })).toBe("unknown label");
    expect(said({ error: "no rank" })).toBe("no rank");
    expect(said({ detail: { reason: "x", message: "In words." } })).toBe("In words.");
    expect(said({ detail: { reason: "seat_cap_exceeded" } })).toContain("Every seat");
    expect(said({ detail: [{ msg: "slug is bad" }] })).toBe("slug is bad");
    expect(said({ detail: [] })).toBe("no reason was given");
  });

  it("never shows a body that is not JSON", () => {
    for (const raw of ["<html><h1>502 Bad Gateway</h1></html>", "", "upstream error"]) {
      expect(refusalWordsOf(raw), raw).toBe(UNREADABLE);
    }
  });
});

describe("the create stays behind the flag", () => {
  const read = (...p: string[]) => readFileSync(join(SRC, "app", ...p), "utf8");

  it("reads the flag on the server and defaults the form to off", () => {
    expect(read("page.tsx")).toContain("bothPlanes={provisionBothPlanes()}");
    expect(COMPONENT).toContain("bothPlanes = false");
    expect(COMPONENT).toContain("bothPlanes ? tenantOutcomeFrom(");
    expect(COMPONENT).toContain("title={madeTitle(done.text)}");
  });
});

describe("the seat field of the New customer form (SGN-6)", () => {
  it("starts at 5, and the create sends that number", () => {
    // `signin_and_joining.md` §3.4. The form SENDS the field, so the Console
    // default never applies to it. The number of the Console is read from its
    // source, so an operator and a founder start with the same count.
    const main = readFileSync(
      join(SRC, "..", "..", "..", "apps", "services", "customer_console", "customer_console", "main.py"),
      "utf8",
    );
    const door = main.match(/^    core_seats: int = Field\(default=(\d+), ge=1\)/m)?.[1];
    // ⚠️ The Aroh release branch (task 7014). The Console that aroh.si runs is
    // from before SGN-6, so its default is 1. The form still sends 5.
    expect(door).toBe("1");
    expect(COMPONENT).toContain('const [coreSeats, setCoreSeats] = useState("5");');
    expect(COMPONENT).toContain("core_seats: Number(coreSeats),");
  });
});
