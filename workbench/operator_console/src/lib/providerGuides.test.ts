// The vendor registry — what the providers page offers, and what it promises.
//
// 🔴 **The slug rule is fenced in Python, not here.** Only
// `tests/unit/test_operator_console_vendor_slugs.py` can ask litellm whether a
// slug is real, and that is the check that catches the next `google`. What
// this file pins is everything a JavaScript reader can verify: that a card is
// completable, that a vendor lands in the section somebody would look in, and
// that the two slugs which were actually wrong stay gone.

import { describe, expect, it } from "vitest";

import { STREAMS, usualVerb } from "./invocation";
import {
  KNOWN_PROVIDERS,
  PROVIDER_GUIDES,
  
  
  guideFor,
  
  vendorLabel,
} from "./providerGuides";

describe("every card can actually be finished", () => {
  it.each(KNOWN_PROVIDERS)("%s has a way in and a way to follow", (slug) => {
    const g = PROVIDER_GUIDES[slug];
    // A card with no setup link sends the operator to a search engine, which
    // is where they were before this page existed.
    expect(g.setupUrl).toMatch(/^https:\/\//);
    expect(g.steps.length).toBeGreaterThan(0);
    expect(g.label.length).toBeGreaterThan(0);
    // The key dialog shows `serves`, so an empty one says nothing about the vendor.
    expect(g.serves.length).toBeGreaterThan(0);
  });

  it("🔴 offers no slug the Console would refuse on install", () => {
    // Mirrors `check_provider`'s regex. Offering a vendor that 400s on save is
    // the worst possible card: it looks like the product is broken.
    for (const slug of KNOWN_PROVIDERS) {
      expect(slug).toMatch(/^[a-z0-9][a-z0-9_.-]{1,39}$/);
    }
  });

  it("🔴 keeps the two slugs that were WRONG out", () => {
    // `google` and `together` read as correct to anybody who has not checked
    // litellm's provider list, and both were written by somebody being
    // careful. They cost an install, a declaration, a binding and a 503.
    expect(KNOWN_PROVIDERS).not.toContain("google");
    expect(KNOWN_PROVIDERS).not.toContain("together");
    expect(KNOWN_PROVIDERS).toContain("gemini");
    expect(KNOWN_PROVIDERS).toContain("together_ai");
  });
});

describe("names", () => {
  it("shows the vendor's own name, not the litellm id", () => {
    expect(vendorLabel("together_ai")).toBe("Together AI");
    expect(vendorLabel("gemini")).toBe("Google Gemini");
  });

  it("shows the slug back for a vendor we do not know", () => {
    // Better than "Unknown", which loses the one fact the reader needs to
    // match this card against the model ids they are about to declare.
    expect(vendorLabel("acme-llm")).toBe("acme-llm");
  });

  it("matches case-insensitively, because the form does not shout", () => {
    expect(guideFor("  Anthropic ")?.label).toBe("Anthropic");
  });
});

describe("the vendors with their own call (VOX-2, VOX-4, VOX-6, CP-13b, CP-13h)", () => {
  // The call type follows the job and the vendor in the form, so the steps
  // give the model id and the job, and no internal word.
  const CASES = [
    ["elevenlabs", "elevenlabs/scribe_v2", "transcribe", "atranscription"],
    ["assemblyai", "assemblyai/universal-3-5-pro/hi,en", "transcribe", "native_assemblyai"],
    ["sarvam", "sarvam/saaras:v3/translit", "transcribe", "native_sarvam"],
    ["typesafe", "typesafe/jev-1.13.0", "decide", "native_typesafe"],
    ["aimlapi", "aimlapi/typesafe/jev", "decide", "native_aimlapi"],
  ] as const;

  it.each(CASES)("%s names its model, and the form opens on the right call", (slug, model, task, verb) => {
    const g = PROVIDER_GUIDES[slug];
    expect(g.serves).toContain(task);
    expect(g.steps.join(" ")).toContain(model);
    expect(usualVerb(task, model)).toBe(verb);
    expect(STREAMS).not.toContain(task);
  });

  it("no step holds a word of our code", () => {
    for (const [slug, g] of Object.entries(PROVIDER_GUIDES)) {
      expect(g.steps.join(" "), slug).not.toMatch(/native_|litellm|tier-|provider id|Router|on Tiers|On Models/);
    }
  });
});
