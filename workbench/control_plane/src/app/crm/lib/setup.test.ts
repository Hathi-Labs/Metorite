// The words of the setup hub (WS-53 CRM-X0). The actions of each state and
// the dialog are in `components/crmX0.test.ts`.
import { describe, expect, it } from "vitest";

import { firstOpen, type ConnectionInfo } from "./connect";
import { connectionLabel, COUNT_LABELS, countLines, countNoun, countRows, hubNote, hubState, modeLabel } from "./setup";

const conn = (status: string): ConnectionInfo =>
  ({ connected: status === "connected", status, mode: "mirror" }) as ConnectionInfo;

describe("the setup hub's words", () => {
  it("names the mode", () => {
    expect(modeLabel("native")).toBe("Metorite is your CRM");
    expect(modeLabel("mirror")).toBe("Synced from Zoho");
    expect(modeLabel(null)).toBe("Not set up");
  });

  it("names the connection of each state", () => {
    const say = (status: string) => connectionLabel(hubState("mirror", conn(status)), conn(status));
    expect(say("connected")).toBe("Connected");
    expect(say("disconnected")).toBe("Disconnected");
    expect(say("needs_reconnect")).toBe("Zoho needs you to connect again");
    expect(say("needs_reset")).toContain("Another Zoho account");
    expect(connectionLabel("native", null)).toBe("No Zoho connection");
  });

  it("says that a disconnected CRM keeps its records", () => {
    expect(hubNote("mirror-disconnected")).toContain("The records stay here");
    expect(hubNote("mirror-needs-reset")).toContain("never mix");
  });

  it("lists every entity, zero included, in one order", () => {
    expect(countLines({ deals: 3 }).map((l) => [l.key, l.count])).toEqual([
      ["leads", 0],
      ["contacts", 0],
      ["organizations", 0],
      ["deals", 3],
      ["activities", 0],
      ["module_records", 0],
    ]);
  });

  it("shows the quotes after the deals, and only when there is one", () => {
    const lines = countLines({ deals: 3, quotes: 2 });
    expect(lines).toHaveLength(7);
    expect(lines[4]).toEqual({ key: "quotes", label: "Quotes", count: 2 });
    expect(countLines({ deals: 3, quotes: 0 })).toEqual(countLines({ deals: 3 }));
  });

  it("has a word for one of each kind", () => {
    const counts = Object.fromEntries([...COUNT_LABELS.map(([key]) => key), "quotes"].map((key) => [key, 1]));
    expect(countLines(counts).map(countNoun)).toEqual([
      "lead", "contact", "company", "deal", "quote", "activity", "other Zoho record",
    ]);
    expect(countLines({ quotes: 2 }).map(countNoun)[4]).toBe("quotes");
    expect(countLines({}).map(countNoun)[0]).toBe("leads");
  });

  it("lands on the first-open choice once the start over leaves no mode", () => {
    const base = { loading: false, settingsMode: null, isAdmin: true } as const;
    expect(firstOpen({ ...base, connection: null })).toBe("native-only");
    expect(firstOpen({ ...base, connection: { ...conn("disconnected"), mode: null } })).toBe(
      "choose",
    );
  });
});

describe("the Salesforce line of the start-over dialog (MIR-1b)", () => {
  it("adds no line for an org with no copy", () => {
    expect(countLines({ deals: 3 }, 0)).toEqual(countLines({ deals: 3 }));
    expect(countLines({ deals: 3 }).map((l) => l.key)).not.toContain("salesforce_records");
  });

  it("adds one labelled line at the end for a copy", () => {
    const lines = countLines({ deals: 3 }, 12);
    expect(lines).toHaveLength(7);
    expect(lines[6]).toEqual({
      key: "salesforce_records",
      label: "Salesforce records (the copy)",
      count: 12,
    });
  });
});

describe("countRows puts the copy below In all (MIR-1b)", () => {
  it("has no copy row with no copy", () => {
    const r = countRows({ deals: 3 }, 0);
    expect(r.copy).toBeNull();
    expect(r.own).toEqual(countLines({ deals: 3 }));
  });

  it("keeps the copy out of the lines that sum to In all", () => {
    const r = countRows({ deals: 3 }, 12);
    expect(r.own.map((l) => l.key)).not.toContain("salesforce_records");
    expect(r.own).toHaveLength(6);
    expect(r.copy?.count).toBe(12);
  });
});
