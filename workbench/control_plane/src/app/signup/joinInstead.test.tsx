/**
 * SGN-4d-2 (task 6947): the line of the sign-up form for a person who can join a
 * company in place of making one.
 */
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { JoinInstead, JoinInsteadLine } from "./JoinInstead";

const co = (id: string, name: string) => ({ id, name, owner: "o@acme.example", members: 3 });
const line = (...companies: ReturnType<typeof co>[]) => renderToStaticMarkup(<JoinInsteadLine companies={companies} />);

describe("the line of the sign-up form", () => {
  it("draws nothing before an answer, and with no company", () => {
    expect(renderToStaticMarkup(<JoinInstead />)).toBe("");
    expect(line()).toBe("");
  });

  it("names one company, or counts more, and links to the join screen", () => {
    const one = line(co("a", "Acme <Labs>"));
    expect(one).toContain("<bdi>Acme &lt;Labs&gt;</bdi> lets people with your address join.");
    expect(one).toMatch(/<a [^>]*href="\/"[^>]*>/);
    expect(one).not.toContain("o@acme.example");
    expect(line(co("a", "A"), co("b", "B"))).toContain("2 companies here let people with your address join.");
  });

  it("stands under the form in both forms, and holds back no press", () => {
    const src = readFileSync(new URL("./SignUpForm.tsx", import.meta.url), "utf8");
    expect(src.match(/<\/form>\s*\)\}\s*<JoinInstead \/>/g)).toHaveLength(2);
    expect(src.match(/JoinInstead/g)).toHaveLength(4); // the import names it two times
  });
});
