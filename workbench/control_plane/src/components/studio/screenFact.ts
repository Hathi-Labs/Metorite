"use client";

/**
 * What a screen frame tells the page about itself (task 6001). The Studio IDE reads it to say whether the app
 * runs. A host that wants the facts wraps the frames in `ScreenFactContext.Provider`. With no provider, a frame
 * tells nobody, so a live app page is not changed.
 */
import { createContext } from "react";

/** One fact of one frame. */
export type ScreenFact =
  /** The document of the frame loaded. */
  | { kind: "loaded" }
  /** The first paint held text (`painted`), or held nothing. */
  | { kind: "painted"; painted: boolean }
  /** The frame left its document, or its beat stopped. It never runs again. */
  | { kind: "dead" };

export const ScreenFactContext = createContext<((fact: ScreenFact) => void) | null>(null);
