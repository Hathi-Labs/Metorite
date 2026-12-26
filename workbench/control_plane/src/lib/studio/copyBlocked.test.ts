/** BRAIN-9e. The words for a copy mark that gives no copy, and each place that says them. */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { copyBlockedLines } from "./copyBlocked";
import { parseConsent } from "./installConsent";
import { openedLines } from "./publish";
import { opensAndCloses } from "./sensitiveChange";

const OLDER = ["item", "cost", "older", "waits"];
const LINE = "Other apps cannot keep a copy of the records in «item» yet, because an older version also gave «cost».";

describe("a copy mark that gives no copy", () => {
  it("names the field of an older version", () => {
    expect(copyBlockedLines([OLDER])).toEqual([LINE]);
    expect(copyBlockedLines([OLDER, ["item", "pay", "older", "waits"], ["case", "x", "older", "waits"]])).toEqual([
      LINE.replace("«cost»", "«cost», «pay»"), LINE.replace("«item»", "«case»").replace("«cost»", "«x»")]);
  });
  // Mutation: the line of a level says "yet", or it names the older field too -> red.
  it("says no «yet» for a field that is protected now, because no version can open it", () => {
    expect(copyBlockedLines([["item", "cost", "level", "waits"], ["item", "pay", "older", "waits"]])).toEqual([
      "Other apps cannot keep a copy of the records in «item», because this app now protects «cost»."]);
  });
  // Mutation: the effect is not read -> red.
  it("says that new copies stop when the version before allowed them", () => {
    expect(copyBlockedLines([["item", "cost", "older", "stops"]])).toEqual([
      "New copies of the records in «item» stop, because an older version also gave «cost»."]);
  });
  it("shows a long name whole, so two alike names stay apart", () => {
    const [a, b] = ["_a", "_b"].map((end) => "k".repeat(50) + end);
    expect(copyBlockedLines([["item", a, "older", "waits"], ["item", b, "older", "waits"]])).toEqual([LINE.replace("«cost»", `«${a}», «${b}»`)]);
  });
  it("gives no line for no row or another shape", () => {
    for (const raw of [undefined, null, "x", [], [["item", "cost"]], [["item", "cost", "other", "waits"]], [7]]) expect(copyBlockedLines(raw)).toEqual([]);
  });
});

describe("each place says it", () => {
  const sync = { copy_blocked: [OLDER] };
  it("the publish box, after the publish", () => expect(openedLines(sync)).toEqual([LINE]));
  it("the box of a prepared version and the restore box, with the label of the table", () => {
    const labelled = LINE.replace("«item»", "«Items»");
    for (const when of ["ahead", "done"] as const) expect(opensAndCloses({ sync, labels: { item: "Items" } }, when).opens).toEqual([labelled]);
  });
  it("the answer of the install consent, and [] from an older gateway", () => {
    const body = { consent: {}, consent_hash: "a", version: 2 };
    expect(parseConsent({ ...body, copy_blocked: [OLDER] })?.copy_blocked).toEqual([LINE]);
    expect(parseConsent(body)?.copy_blocked).toEqual([]);
  });
  it("both install screens draw it", () => {
    for (const f of ["InstallConsent.tsx", "InstallWords.tsx"]) {
      expect(readFileSync(new URL(`../../components/studio/${f}`, import.meta.url), "utf-8")).toContain("answer.copy_blocked.map(");
    }
  });
});
