// The editor must name only what the S2 server knows (task 4942). The test
// reads the Python source, so a rename on either side fails here.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { COMMON_FIELDS, commonField, SOURCE_TAG_PATTERN } from "./editorState";

const gateway = (name: string) =>
  readFileSync(new URL(`../../../../../../../apps/services/gateway/gateway/routes/crm/${name}`, import.meta.url), "utf-8");

const keysOf = (constant: string) => {
  const body = new RegExp(`^${constant}[^\\n]*= \\(\\n([\\s\\S]*?)^\\)`, "m").exec(gateway("form_targets.py"));
  return [...(body?.[1] ?? "").matchAll(/^ {4}\("([a-z_.]+)"/gm)].map((m) => m[1]);
};

describe("the editor and the S2 server", () => {
  it.each([["lead", "LEAD_COLUMNS"], ["deal", "DEAL_COLUMNS"]])("each ready %s field maps to a server column", (target, constant) => {
    const keys = keysOf(constant);
    expect(keys.length).toBeGreaterThan(5);
    for (const { id } of COMMON_FIELDS) {
      const mapped = commonField(id, target, []).maps_to;
      if (mapped) expect(keys, id).toContain(mapped.field_key);
    }
  });
  it("takes the same source tags", () => {
    const rule = /^TAG_RE = re\.compile\(r"\\A(.*)\\Z"\)$/m.exec(gateway("forms.py"));
    expect(`^${rule?.[1]}$`).toBe(SOURCE_TAG_PATTERN.source);
  });
});
