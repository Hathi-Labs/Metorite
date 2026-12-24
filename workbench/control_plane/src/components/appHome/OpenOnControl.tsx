"use client";

/**
 * "Open on" for one app (AH-1, `navigation_shell.md` §4.6.5).
 *
 * The member chooses where the sidebar opens this app: on its dashboard (the
 * Home), or where they left off. The default is the dashboard. The control sits in the header of the
 * Home, beside the main job, because the member meets the choice there.
 *
 * It is a controlled field. The page reads the choice with `openOnOf` and
 * saves it with `saveOpenOn` (`lib/shell/shellPrefs.ts`), in the layout of
 * §8.2. A preview passes its own state.
 */
import { SelectButton } from "@/components/ui/SelectButton";
import type { OpenOnChoice } from "@/lib/nav";

import { HOME_NAV_LABEL } from "./model";

export const OPEN_ON_LABELS: Readonly<Record<OpenOnChoice, string>> = Object.freeze({
  // AH-6: the member reads "Dashboard", the name of the first entry of the
  // app's side navigation. The stored value stays `home`.
  home: HOME_NAV_LABEL,
  last: "Where I left off",
});

const OPTIONS = [
  { value: "home", label: OPEN_ON_LABELS.home },
  { value: "last", label: OPEN_ON_LABELS.last },
] as const;

export function OpenOnControl({
  appLabel,
  value,
  onChange,
  disabled = false,
}: {
  /** The app name, for the label: "Open Projects on". */
  appLabel: string;
  value: OpenOnChoice;
  onChange: (next: OpenOnChoice) => void;
  disabled?: boolean;
}) {
  // The house dropdown (`SelectButton`), never a native select: its list is
  // portalled and takes the tokens. "Dashboard" is the default, so its arrow says so.
  return (
    <div data-open-on="">
      <SelectButton
        label={`Open ${appLabel} on`}
        prefix="Open on:"
        value={value}
        defaultValue="home"
        widthClass="w-56"
        options={OPTIONS}
        disabled={disabled}
        onChange={(v) => onChange(v === "last" ? "last" : "home")}
      />
    </div>
  );
}

export default OpenOnControl;
