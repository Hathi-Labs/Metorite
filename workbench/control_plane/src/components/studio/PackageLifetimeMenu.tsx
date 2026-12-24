"use client";

/**
 * The end date of an app page in the "⋯" menu of the app bar (`package_host.md` §6.2, PKG-10e-2,
 * task 2971, STU-UX-1 task 5592), dark behind `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task
 * 5554). With the flag off, the page draws `PackageLifetimeBar.tsx`, the bar of before.
 *
 * The owner of a private install finds the end date as one quiet line in the "⋯" menu of the app
 * bar, with Keep. At 7 days or fewer, a notice with Keep shows beside the menu. An archived app
 * shows "Archived" with Restore at all times. Keep removes the end date and the menu line goes
 * away. Restore starts the 30 days again, and the menu reads the lifetime once more. An error
 * shows the sentence of the gateway beside the menu. A read that fails, an install that is not
 * private and a member who is not the owner draw nothing. Fence: `PackageLifetimeMenu.test.tsx`.
 */
import { useState } from "react";

import CardMenu from "@/components/studio/CardMenu";
import Button from "@/components/ui/Button";
import {
  type FlowState, barState, barText, createLifetimeFlow, getLifetime, lifetimeKey, needsNotice,
} from "@/lib/studio/packageLifetime";
import { useCachedResource } from "@/lib/useCachedResource";

export default function PackageLifetimeMenu({ pkg }: { pkg: string }) {
  const lifetime = useCachedResource(lifetimeKey(pkg), () => getLifetime(pkg));
  const [view, setView] = useState<FlowState>({ busy: false, kept: false, problem: null });
  const [flow] = useState(() => createLifetimeFlow(pkg, { onChange: setView }));

  const read = lifetime.data;
  const install = read?.kind === "bar" ? read.install : null;
  const state = barState(install);
  const words = install ? barText(install) : null;
  if (view.kept || !install || state === "none" || !words) return null;
  const { busy, problem } = view;
  const notice = needsNotice(install);
  const press = state === "ends"
    ? () => { void flow.press("keep"); }
    : async () => { if (await flow.press("restore")) lifetime.refresh(); };

  // It sits among the buttons of the app bar. Far from the end date it is one quiet line in the
  // "⋯" menu. At 7 days or fewer, and when archived, a notice shows beside it with the same verb.
  return (
    <>
      {notice ? (
        <span role="status" className="flex items-center gap-2 text-xs text-warning">
          <span>{words}</span>
          <Button type="button" variant="secondary" size="sm" loading={busy} onClick={press}>
            {state === "ends" ? "Keep" : "Restore"}
          </Button>
        </span>
      ) : null}
      <CardMenu name="this app" note={words} busy={busy}
        items={[{ label: state === "ends" ? "Keep this app" : "Restore this app", icon: state === "ends" ? "Pin" : "Undo2", onSelect: press }]} />
      {problem ? <span role="alert" className="text-xs text-destructive">{problem}</span> : null}
    </>
  );
}
