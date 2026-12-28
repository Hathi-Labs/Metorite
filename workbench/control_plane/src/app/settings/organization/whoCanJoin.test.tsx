// SGN-3 and SGN-4a (tasks 6616, 6944): the "Who can join" control. The acts in a browser are in
// `e2e/who-can-join.spec.ts`.
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  type DomainJoin,
  WhoCanJoinCard,
  domainWords,
  readOutcome,
  removalCopy,
} from "./WhoCanJoin";

const OFF: DomainJoin = { domain: "acmelabs.com", public: false, join: false, domains: [], claimed: [] };

function html(over: Partial<DomainJoin> = {}, props: { busy?: boolean; error?: string; done?: string } = {}) {
  return renderToStaticMarkup(
    <WhoCanJoinCard
      state={{ ...OFF, ...over }}
      busy={props.busy ?? false}
      error={props.error ?? ""}
      done={props.done}
      onChange={() => {}}
      onRemove={() => {}}
    />,
  );
}

describe("what a read means", () => {
  it("hides the control when the flag is off, and for a person who is not an owner", () => {
    expect(readOutcome(404, { detail: "Not Found" })).toEqual({ kind: "hidden" });
    expect(readOutcome(403, { detail: "no" })).toEqual({ kind: "hidden" });
  });

  it("never reads a failure as hidden or as off", () => {
    for (const [status, body] of [[500, null], [502, OFF], [200, null], [200, []]] as const) {
      expect(readOutcome(status, body)).toEqual({ kind: "error" });
    }
  });

  it("takes a whole answer", () => {
    expect(readOutcome(200, OFF)).toEqual({ kind: "ready", state: OFF });
  });

  it("offers nothing to remove when the gateway is one release back", () => {
    const older = { domain: "acmelabs.com", public: false, join: true, domains: ["acme.in"] };
    expect(readOutcome(200, older)).toEqual({
      kind: "ready",
      state: { ...OFF, join: true, domains: ["acme.in"], claimed: [] },
    });
  });
});

describe("the control", () => {
  it("names the reader's own domain on a switch that is off", () => {
    const page = html();
    expect(page).toContain("People with an @acmelabs.com address can join");
    expect(page).toContain('aria-checked="false"');
    expect(page).toContain('for="who-can-join"');
  });

  it("names each domain that is open, and not the reader's own", () => {
    const page = html({ join: true, domains: ["acme.in", "acme.co"] });
    expect(page).toContain("People with an @acme.in or @acme.co address can join");
    expect(page).toContain('aria-checked="true"');
    expect(page).not.toContain("acmelabs.com");
  });

  it("offers no switch to a public address, and says why", () => {
    const page = html({ domain: "gmail.com", public: true });
    expect(page).not.toContain('role="switch"');
    expect(page).toContain("Anyone can get an address at gmail.com");
    expect(page).toContain("invite people from Members");
  });

  it("lets an owner with a public address turn it off", () => {
    const page = html({ domain: "gmail.com", public: true, join: true, domains: ["acme.in"] });
    expect(page).toContain('aria-checked="true"');
    expect(page).toContain("@acme.in");
  });

  it("stops a second press while it saves, and shows an error beside the switch", () => {
    expect(html({}, { busy: true })).toMatch(/disabled=""[\s\S]*Saving…/);
    expect(html({}, { error: "Nothing changed." })).toContain('role="alert"');
  });

  it("joins the names of domains in words", () => {
    expect(domainWords(["a.com"])).toBe("@a.com");
    expect(domainWords(["a.com", "b.com", "c.com"])).toBe("@a.com, @b.com or @c.com");
  });
});

describe("the removal of a domain", () => {
  it("shows only when the company holds a domain, with the join on or off", () => {
    expect(html()).not.toContain("Remove domain");
    expect(html({ claimed: ["acme.in"] })).toMatch(/Sign-in requests from @acme\.in can still reach you[\s\S]*Remove domain</);
    const page = html({ join: true, domains: ["acme.in"], claimed: ["acme.co", "acme.in"] });
    expect(page).toMatch(/Your company uses @acme\.co and @acme\.in\.[\s\S]*Remove domains</);
  });

  it("is there for an owner with a public address, who has no switch", () => {
    const page = html({ domain: "gmail.com", public: true, claimed: ["acme.in"] });
    expect(page).not.toContain('role="switch"');
    expect(page).toContain("Remove domain");
  });

  it("waits while a request is out", () => {
    expect(html({ public: true, claimed: ["acme.in"] }, { busy: true })).toMatch(/disabled=""[^>]*>[^<]*(<[^>]*>)*Remove domain/);
  });

  it("says in plain words what changes", () => {
    const one = removalCopy(["acme.com"]);
    expect(one.title).toBe("Remove @acme.com?");
    expect(one.body).toContain("People with an @acme.com address can no longer find your company.");
    expect(one.note).toContain("People who already joined stay.");
    expect(one.confirm).toBe("Remove domain");
    const two = removalCopy(["acme.co", "acme.in"]);
    expect(two.title).toBe("Remove @acme.co and @acme.in?");
    expect(two.body).toContain("an @acme.co or @acme.in address");
    expect(two.confirm).toBe("Remove domains");
  });

  it("says the result where a screen reader hears it", () => {
    expect(html({}, { done: removalCopy(["acme.com"]).done })).toMatch(/role="status"[^>]*><span[^>]*>Removed @acme\.com\./);
    expect(html({}, { done: "Removed.", busy: true })).not.toContain("Removed.");
  });
});

describe("the request", () => {
  const source = readFileSync(`${__dirname}/WhoCanJoin.tsx`, "utf8");

  it("sends one word, and never a domain or an organization", () => {
    expect(source.match(/JSON\.stringify\([^)]*\)/g)).toEqual(["JSON.stringify({ join })"]);
    expect(source).toContain('fetch(PATH, { method: "DELETE" })');
  });

  it("is on the page of the organization", () => {
    expect(readFileSync(`${__dirname}/BrandingTab.tsx`, "utf8")).toContain("<WhoCanJoin />");
  });
});
