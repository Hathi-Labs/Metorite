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

  it("leaves plain text alone", () => {
    expect(plainSkillText("Web access and file writing.")).toBe("Web access and file writing.");
  });
});
