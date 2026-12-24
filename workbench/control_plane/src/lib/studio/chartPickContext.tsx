"use client";

/**
 * The React context of a chart tile that opens the list of one group (STU-LY-7c-2, `studio_layouts.md` §5 L4).
 * The app frame supplies the Provider around a dashboard chart tile with a list link. Chat supplies none, so the
 * value is `null`, and a chart in chat stays as it was: no pick, and no menu of the groups.
 *
 * Its own client module, as `dataContext.tsx`: a server module may not import `createContext`.
 */
import { createContext } from "react";

import type { AggGroup } from "./aggregateModel";

export interface ChartPick {
  /** The `bucket` value of a drawn group, or `null` when that group gets no link. */
  bucketOf: (group: AggGroup) => string | null;
  /** Open the list of the group with this `bucket` value. */
  open: (bucket: string) => void;
  /** The title of the tile, for the name of the menu of the groups. */
  title: string;
}

export const ChartPickContext = createContext<ChartPick | null>(null);
