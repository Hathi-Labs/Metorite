/**
 * A learned preference that no draft reads says so (task 6913). The gateway
 * sends `applies: false` for a DOMAIN memory of a free mail host.
 */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LearnedPreferenceRow } from "../components/automation/ai-settings/SettingsTab";
import { unusedPreferenceNote } from "./learnedPreferences";
import type { LearnedPattern } from "./types";

const free: LearnedPattern = {
  id: "1", pattern: "Offer the old price.", weight: 1, kind: "FACT",
  scope_type: "DOMAIN", scope_value: "gmail.com", applies: false,
};

const row = (p: LearnedPattern) =>
  renderToStaticMarkup(createElement(LearnedPreferenceRow, { p, onForget: () => {} }));

describe("learned preferences: a memory that drafts do not use", () => {
  it("says so on the row, and keeps the button that forgets it", () => {
    const html = row(free);
    expect(html).toContain("Drafts do not use this, because gmail.com is a free mail service.");
    expect(html).toContain("Offer the old price.");
    expect(html).toContain('title="Forget this"');
    expect(html).not.toContain("writing style");
  });

  it("says that a preference can still shape the writing style", () => {
    const note = unusedPreferenceNote({ ...free, kind: "PREFERENCE" });
    expect(note).toBe(
      "Drafts do not use this, because gmail.com is a free mail service. " +
        "It can still shape your learned writing style.",
    );
    expect(note).not.toMatch(/never used/i);
  });

  it("keeps the look of a company domain, a sender and an old answer", () => {
    const others: LearnedPattern[] = [
      { ...free, scope_value: "acme.co.uk", applies: true },
      { ...free, scope_type: "SENDER", scope_value: "ann@gmail.com", applies: true },
      { ...free, applies: undefined },
    ];
    for (const p of others) {
      expect(unusedPreferenceNote(p)).toBeNull();
      expect(row(p)).not.toContain("Drafts do not use");
    }
  });
});
