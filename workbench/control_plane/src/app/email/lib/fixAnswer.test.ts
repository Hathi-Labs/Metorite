import { describe, expect, it } from "vitest";
import { fixProblems } from "./fixAnswer";

describe("fixProblems", () => {
  it("says nothing when the whole Fix worked", () => {
    expect(fixProblems({ status_correction: {} }, "why")).toEqual([]);
    expect(fixProblems({}, "")).toEqual([]);
  });

  it("names the lost explanation and the next step", () => {
    expect(fixProblems({ lesson_saved: false }, "Quotes wait for them.")).toEqual([
      "Your explanation was not saved. Send it again.",
    ]);
  });

  it("claims no lost explanation when the member typed none", () => {
    expect(fixProblems({ lesson_saved: false }, "  ")).toEqual([
      "The rest of your correction was not saved. Send it again.",
    ]);
  });

  it("says that the label did not change", () => {
    expect(
      fixProblems({ status_correction: { label_changed: false } }, ""),
    ).toEqual(["The label did not change. Send the correction again."]);
  });

  it("tells a busy thread from a mailbox that needs a new sign-in", () => {
    const say = (label_problem: "busy" | "sign_in") =>
      fixProblems(
        { status_correction: { label_changed: false, label_problem } },
        "",
      )[0];
    expect(say("busy")).toBe(
      "The label did not change, because other work was using this thread. Send the correction again.",
    );
    expect(say("sign_in")).toBe(
      "The label did not change. This mailbox needs a new sign-in. Reconnect to sign in again.",
    );
    expect(say("sign_in")).not.toContain("Send the correction again");
  });
});
