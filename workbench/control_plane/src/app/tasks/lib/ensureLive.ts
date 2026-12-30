/**
 * Load the task store on a page that does not load it (My Day, My tasks). A
 * load reads every task of the member, so the first act does it, once.
 */
import { productName } from "@/lib/brand";

import { useTaskStore } from "./taskStore";
import { VIEW_TITLES } from "./viewTitles";

export const LOAD_FAILED = `${productName()} could not load ${VIEW_TITLES.inbox}. Try again.`;

let loading: Promise<void> | null = null;
/** A demo store (no gateway) writes nothing, so it fails loudly. */
export async function ensureLive(): Promise<void> {
  if (useTaskStore.getState().backend !== "live") {
    loading ??= useTaskStore
      .getState()
      .hydrate()
      .finally(() => {
        loading = null;
      });
    await loading;
  }
  if (useTaskStore.getState().backend !== "live") throw new Error(LOAD_FAILED);
}
