import { describe, expect, it } from "vitest";
import { plainSkillText } from "./plainSkillText";

describe("plainSkillText", () => {
  it("drops the board ids and keeps the tool name", () => {
    expect(
      plainSkillText(
        "fast typed decisions (decide, WS-31 CP-13d), the text of a chat attachment (read_attachment, H-229), and a look (analyze_image, WS-VOX VOX-3).",
      ),
    ).toBe("fast typed decisions (decide), the text of a chat attachment (read_attachment), and a look (analyze_image).");
  });

  it("removes a bracket that holds only ids", () => {
    expect(plainSkillText("the missing fields of a task (P-1a, task 3112): they change nothing.")).toBe(
      "the missing fields of a task: they change nothing.",
    );
  });

  it("keeps a standard or a product name that looks like an id", () => {
    expect(plainSkillText("Reads SHA-256, UTF-8, ISO-8601 dates, GPT-4 output and VAT-5 returns.")).toBe(
      "Reads SHA-256, UTF-8, ISO-8601 dates, GPT-4 output and VAT-5 returns.",
    );
  });

  it("leaves no dangling see when a task number goes", () => {
    expect(plainSkillText("Use ISO-8601 for dates (see task 12).")).toBe("Use ISO-8601 for dates.");
  });

  it("leaves plain text alone", () => {
    expect(plainSkillText("Web access and file writing.")).toBe("Web access and file writing.");
  });
});
