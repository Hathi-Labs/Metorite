import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { joinedNotice } from "@/lib/joinedNotice";

import { helperReceipt } from "./suggestions";

const page = readFileSync(join(__dirname, "../dashboard/page.tsx"), "utf-8");
const vera = { name: "Vera Rao", email: "vera.rao@x.io" };

describe("PJM-8: the People dashboard names the helper", () => {
  it("shows the name in both halves of the message", () => {
    const joined = joinedNotice([{ subject: vera.email, name: vera.name }]);
    const said = helperReceipt(vera, "Flash the board", joined);
    expect(said).toBe(
      "Vera Rao assigned to “Flash the board”. Added Vera Rao to the project. Remove them in Share.",
    );
  });

  it("shows no address when the directory holds one as the name", () => {
    const said = helperReceipt({ ...vera, name: vera.email }, "T", null);
    expect(said).toBe("vera.rao assigned to “T”.");
  });

  it("is what the page uses, and the question uses the name too", () => {
    expect(page).toContain("setAssigned(helperReceipt(helper, title, joined))");
    expect(page).toContain("window.confirm(`Assign ${who} to");
  });
});
