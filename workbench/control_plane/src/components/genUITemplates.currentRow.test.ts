/**
 * STU-LY-6c fence: the grid marks the row whose item is open beside it, and no other grid changes.
 *
 * Mutation: drop `aria-current` or the tint from either row layout of `DataGrid`, and a case turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { DataGrid, GridCurrentRow } from "./genUITemplates";

const DATA = { columns: ["Job"], openBase: "?sel=", rows: [{ id: "r1", cells: ["Press"] }, { id: "r2", cells: ["Belt"] }] };

const draw = (current: string | null, layout?: "stacked" | "table") =>
  renderToStaticMarkup(createElement(GridCurrentRow.Provider, { value: current },
    createElement(DataGrid, { data: DATA, layout })));

describe("the current row of a grid (STU-LY-6c)", () => {
  for (const layout of ["table", "stacked"] as const) {
    it(`marks one row in the ${layout} layout, with a tint and a bar`, () => {
      const html = draw("r2", layout);
      expect(html.match(/aria-current="true"/g)).toHaveLength(1);
      expect(html).toContain("inset 3px 0 0 var(--primary)");
      const marked = html.slice(html.indexOf('aria-current="true"'));
      expect(marked).toContain("Belt");
      expect(marked).not.toContain("Press");
    });

    it(`marks no row in the ${layout} layout with no current id`, () => {
      expect(draw(null, layout)).not.toContain("aria-current");
      expect(draw("gone", layout)).not.toContain("aria-current");
    });
  }
});
