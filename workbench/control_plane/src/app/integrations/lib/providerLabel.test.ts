import { describe, expect, it } from "vitest";
import { providerLabel } from "./providerLabel";

describe("providerLabel", () => {
  it("names a known provider", () => {
    expect(providerLabel("google")).toBe("Google");
    expect(providerLabel("whatsapp")).toBe("WhatsApp");
  });
  it("turns an unknown id into words", () => {
    expect(providerLabel("zoho_books")).toBe("Zoho books");
    expect(providerLabel("acme-crm")).toBe("Acme crm");
  });
  it("keeps an own API apart from the service of the same name, for the install consent", () => {
    expect(providerLabel("api:github")).not.toBe(providerLabel("github"));
  });
  it("returns an empty text for no provider", () => {
    expect(providerLabel(null)).toBe("");
  });
});
