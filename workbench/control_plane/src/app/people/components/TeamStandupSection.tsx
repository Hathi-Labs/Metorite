"use client";

/**
 * Team standups, on My Profile (CH-TEAM-3c-1, task 6436).
 *
 * Spec: `project-docs/specs/whatsapp_assistant_channel.md` §19.3 CH-TEAM-3.
 * Owner answer 51f18b0e (2026-12-23, q1_open).
 *
 * One switch sets `team_digest_line_off`, so the member's own line is out of
 * each team standup.
 *
 * - ⚠️ **The server decides whether the section draws.** The prefs read gives
 *   `team_digest_open: true` only in an org where a team standup can post. An
 *   absent key, a failed read and "not read yet" draw NOTHING.
 * - It reads and saves through the one prefs client in `@/lib/shell/feed`.
 *
 * `TeamStandupPanel` draws a view and holds no state, so a test renders it
 * with no DOM (`profileDigestLine.test.ts`).
 */

import { useEffect, useState } from "react";

import Icon from "@/components/Icon";
import Switch from "@/components/ui/Switch";
import { type FeedPrefs, loadFeedPrefs, saveFeedPref } from "@/lib/shell/feed";

/** The key in `user_settings.my_day_prefs`. */
const LINE_OFF_KEY = "team_digest_line_off";

export const LINE_OFF_LABEL = "Leave my line out of team standups";
export const LINE_OFF_SAVE_FAILED = "Could not save the standup setting. Try again.";

/** The state of the switch, or `null` when the section must not draw. */
export function lineOffView(prefs: FeedPrefs | null): boolean | null {
  if (prefs?.team_digest_open !== true) return null;
  return prefs[LINE_OFF_KEY] === true;
}

/** Read the switch. It is the ONE read of the section, so the org gate holds. */
export function loadLineOffView(): Promise<boolean | null> {
  return loadFeedPrefs().then(lineOffView);
}

/** Save the switch. It gives the stored value, or `null` when the save failed. */
export async function saveLineOff(next: boolean): Promise<boolean | null> {
  const stored = await saveFeedPref(LINE_OFF_KEY, next);
  return stored === null ? null : stored[LINE_OFF_KEY] === true;
}

export function TeamStandupSection() {
  const [lineOff, setLineOff] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    void loadLineOffView().then((view) => {
      if (live) setLineOff(view);
    });
    return () => {
      live = false;
    };
  }, []);

  // The tap saves at once. The switch shows what the server stored, and a
  // failed save keeps the old value with a named error.
  async function onChange(next: boolean) {
    setSaving(true);
    setFailed(false);
    try {
      const stored = await saveLineOff(next);
      if (stored === null) setFailed(true);
      else setLineOff(stored);
    } finally {
      setSaving(false);
    }
  }

  return <TeamStandupPanel lineOff={lineOff} saving={saving} failed={failed} onChange={onChange} />;
}

/** What the section draws for one view. No state, no fetch, no effect. */
export function TeamStandupPanel({
  lineOff,
  saving = false,
  failed = false,
  onChange,
}: {
  /** `null` draws nothing: no team channels, or not read. */
  lineOff: boolean | null;
  saving?: boolean;
  /** The last save failed. The old value stays. */
  failed?: boolean;
  onChange: (next: boolean) => Promise<void> | void;
}) {
  if (lineOff === null) return null;

  return (
    <section className="rounded-xl border border-border p-3" aria-labelledby="standup-heading">
      <div id="standup-heading" className="flex items-center gap-2 text-xs font-medium text-foreground">
        <Icon name="Users" className="h-4 w-4" />
        Team standups
      </div>
      <label className="mt-2 flex items-start gap-2.5">
        <Switch
          checked={lineOff}
          disabled={saving}
          onChange={(next) => void onChange(next)}
          label={LINE_OFF_LABEL}
        />
        <span className="space-y-0.5">
          <span className="block text-xs font-medium text-foreground">{LINE_OFF_LABEL}</span>
          <span className="block text-[11px] text-muted-foreground">
            A team standup shows the done, focus and blocked tasks of each person. Turn this on to
            leave your line out of each one.
          </span>
          {saving && (
            <span className="block text-[11px] text-muted-foreground" role="status">
              Saving…
            </span>
          )}
        </span>
      </label>
      {failed && (
        <p className="mt-1 text-[11px] text-destructive" role="alert">
          {LINE_OFF_SAVE_FAILED}
        </p>
      )}
    </section>
  );
}
