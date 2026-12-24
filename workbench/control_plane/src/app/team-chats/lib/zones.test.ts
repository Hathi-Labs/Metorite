/** The time zones of "Add a group" (TC-4): a person finds one by its plain name. */
import { describe, expect, it } from "vitest";

import { filterOptions } from "@/components/ui/SelectButton";

import { phoneZones } from "./zones";

const find = (inUse: string, words: string) => filterOptions(phoneZones(inUse), words);

describe("the zone box", () => {
  it("finds Kolkata under the old name that Chrome gives", () => {
    expect(find("Asia/Calcutta", "kolkata").map((o) => o.value)).toContain("Asia/Calcutta");
    expect(find("Asia/Calcutta", "kolkata")[0].label).toBe("India time (Asia/Calcutta)");
  });

  it("gives India before the towns of Indiana", () => {
    expect(find("Asia/Calcutta", "India")[0].value).toBe("Asia/Calcutta");
    // From another country, the plain name finds it.
    expect(find("Asia/Dubai", "India time").map((o) => o.value)).toContain("Asia/Calcutta");
  });

  it("keeps the zone in use first, once, and still finds a raw name", () => {
    const all = phoneZones("Asia/Dubai").map((o) => o.value);
    expect(all[0]).toBe("Asia/Dubai");
    expect(new Set(all).size).toBe(all.length);
    expect(find("Asia/Dubai", "new york").map((o) => o.value)).toEqual(["America/New_York"]);
  });
});
