"use client";

/**
 * The door of the test view of the Studio IDE (task 6001), kept across saves.
 *
 * The rows that a person changed stay while the tables stay: a save of new code makes no new door. A save that
 * changes the fields, the sample rows or the actions of the draft starts again from the sample rows. The key
 * below says which case holds. `reset` puts the sample rows back at once, and every reader draws them again.
 */
import { useCallback, useMemo, useState } from "react";

import { invalidate } from "@/lib/dataCache";

import { doorPrefix } from "./dataDoor";
import { frameDoorActions, frameDoorFields, frameDoorSamples } from "./draftFrame";
import { draftAsset } from "./realDoor";
import { makeTestDoor, type TestDoor } from "./sampleRows";

/** A short stable hash of a string, so the scope of a door names its tables. */
function shortHash(text: string): string {
  let h = 5381;
  for (let i = 0; i < text.length; i++) h = ((h << 5) + h + text.charCodeAt(i)) | 0;
  return (h >>> 0).toString(36);
}

/** The text that says which tables the draft has. The same text means the same rows may stay. */
export function testDoorKey(pkg: string, manifest: unknown, codeFirst: boolean): string {
  return JSON.stringify([pkg, codeFirst, frameDoorFields(manifest), frameDoorSamples(manifest), frameDoorActions(manifest)]);
}

export interface TestDoorHandle {
  door: TestDoor;
  /** Put the sample rows back. */
  reset: () => void;
  /** Counts the resets, so a view can mount again and read the rows again. */
  resetKey: number;
}

export function useTestDoor(pkg: string, manifest: unknown, codeFirst: boolean): TestDoorHandle {
  const key = useMemo(() => testDoorKey(pkg, manifest, codeFirst), [pkg, manifest, codeFirst]);
  const door = useMemo(
    // STU-ART: the rows are samples, and the pictures are the graphics of the draft, a read of the app itself.
    () => Object.assign(makeTestDoor(`${pkg}:${shortHash(key)}`, frameDoorFields(manifest), {
      samples: frameDoorSamples(manifest), actions: frameDoorActions(manifest), codeFirst,
    }), { asset: draftAsset(pkg) }),
    // The key stands for the manifest: a save that keeps the tables keeps the door.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );
  const [resets, setResets] = useState(0);
  const reset = useCallback(() => {
    door.reset();
    // The parts of the kit keep their reads in the cache of the page. Drop them, then mount the views again.
    invalidate(doorPrefix(door));
    setResets((n) => n + 1);
  }, [door]);
  return { door, reset, resetKey: resets };
}
