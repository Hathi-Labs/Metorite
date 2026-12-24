"use client";

/**
 * The hook of the Studio IDE edit state (`ai_studio.md` §6.3, slice G3c). The reducer and the save
 * step are in `draftEditor.ts`. This file only wires them to React, the draft watch and the leave guard.
 */
import { useCallback, useReducer, useRef } from "react";

import type { DraftWatch } from "./draftWatch";
import { CLEAN, codeKey, changeCount, codeValue, commitSave, editLocked, editTextOf, isDirty, newerDraft, reduce, shownManifest, type EditState } from "./draftEditor";
import type { JsonFault } from "./draftSave";
import { useLeaveGuard } from "./useLeaveGuard";

export interface DraftEditor {
  state: EditState;
  dirty: boolean;
  /** The manifest the tabs draw: the working copy, else the stored draft. */
  shown: unknown;
  /** A newer draft exists than the one that the edit began from. */
  newer: boolean;
  /** An edit from the Data or Views tab. Ignored while the Code text does not parse. */
  edit: (manifest: unknown) => void;
  /** The text of the Code tab. */
  typeCode: (text: string) => void;
  /** ONE-4: hold a text of one form part that the draft cannot take, as a fault with its line. */
  hold: (part: string, text: string, fault: JsonFault) => void;
  /** The tabs take no edit: the Code text does not parse, or a save is in flight. */
  locked: boolean;
  /** The text of the Code tab, or null to show the manifest. */
  codeText: string | null;
  /** The key of the Code editor: a new key is a new editor with no undo history. */
  codeKey: string;
  /** How many places differ from the stored draft. */
  changes: number;
  /** The text of the edit, for "Copy my JSON". */
  editText: string;
  save: () => void;
  revert: () => void;
  /** Drop the edit and read the stored draft again. */
  reload: () => void;
}

export function useDraftEditor(pkg: string, watch: DraftWatch, pendingText = 0): DraftEditor {
  const [state, dispatch] = useReducer(reduce, CLEAN);
  const { draft } = watch;
  // Text typed in a field and not yet committed counts as an edit: the bar and the leave guard see it.
  const dirty = isDirty(state, draft) || pendingText > 0;
  // Leaving with an edit asks first: the browser's prompt for a reload or a closed tab, and a confirm for an in-app link.
  const never = useRef(false);
  useLeaveGuard(dirty, never);

  const edit = useCallback((manifest: unknown) => { if (draft) dispatch({ type: "edit", manifest, draft }); }, [draft]);
  const typeCode = useCallback((text: string) => { if (draft) dispatch({ type: "code", text, draft }); }, [draft]);
  const hold = useCallback((part: string, text: string, fault: JsonFault) => { if (draft) dispatch({ type: "hold", part, text, fault, draft }); }, [draft]);
  const revert = useCallback(() => dispatch({ type: "revert" }), []);
  const reload = useCallback(() => { dispatch({ type: "revert" }); watch.refresh(); }, [watch]);
  const save = useCallback(() => {
    if (!draft || state.saving) return;
    dispatch({ type: "saving" });
    commitSave(pkg, state, draft).then(
      ({ action, adopt }) => {
        // The page adopts the saved draft first, so the facts that Mira reads carry the new hash.
        if (adopt) watch.adopt(adopt);
        dispatch(action);
      },
      () => dispatch({ type: "settled", notice: { kind: "failed", text: "The save did not finish. Nothing was saved, and your edit is still here. Press Save again." } }),
    );
  }, [pkg, draft, state, watch]);

  return {
    state, dirty, shown: shownManifest(state, draft), newer: newerDraft(state, draft),
    locked: editLocked(state), codeText: codeValue(state, draft), codeKey: codeKey(state, draft),
    changes: changeCount(state, draft),
    editText: editTextOf(state, draft),
    edit, typeCode, hold, save, revert, reload,
  };
}
