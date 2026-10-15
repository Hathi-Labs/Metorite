"use client";

/**
 * What I hear about, on My Profile (WS-27aq-1, D-h).
 *
 * Spec: `project-docs/specs/project_management_app.md`, the box "Audit
 * outcome 2026-10-16 — WS-27aq-1".
 *
 * One switch for each kind a member may turn off, everywhere. The list shows
 * ONLY those kinds, and one sentence says what always arrives, so the page
 * never draws a switch that does nothing. A mute of one project lives on the
 * project's own menu in Projects, beside "Watch project".
 *
 * It sits beside the Reach section, not in Projects settings, because D81
 * gives Projects settings the organization and space scopes only. Every
 * decision is in `app/projects/lib/notifications.ts`, where vitest reaches it.
 * ⚠️ It draws nothing until the read answers, so a switch never guesses "on"
 * for a member who turned it off.
 */

import { useCallback, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { Checkbox } from "@/components/ui/Checkbox";
import {
  type NotificationPrefs,
  type SilenceableKind,
  notificationPrefsApi,
} from "@/app/projects/lib/api";
import { ALWAYS_ARRIVES, kindRows } from "@/app/projects/lib/notifications";

export function NotificationPrefsSection() {
  const [prefs, setPrefs] = useState<NotificationPrefs | null>(null);
  const [busy, setBusy] = useState<SilenceableKind | null>(null);
  const [failed, setFailed] = useState(false);

  // A failed read keeps what the section already holds. Before the first
  // answer that is nothing, so the section stays hidden. After it, the last
  // state the server confirmed stays on screen with the alert below.
  const reload = useCallback(async () => {
    try {
      setPrefs(await notificationPrefsApi.get());
    } catch {
      // Keep the last confirmed state.
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const rows = kindRows(prefs);
  if (!rows.length && !failed) return null;

  async function onToggle(kind: SilenceableKind, enabled: boolean) {
    const before = prefs;
    setBusy(kind);
    setFailed(false);
    // Optimistic: the write is idempotent. A failure puts back the state the
    // member had, so a switch never shows a setting that did not save.
    setPrefs((p) => (p ? { ...p, kinds: { ...p.kinds, [kind]: enabled } } : p));
    try {
      await notificationPrefsApi.setKind(kind, enabled);
      await reload();
    } catch {
      setPrefs(before);
      setFailed(true);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="rounded-xl border border-border p-3">
      <div className="flex items-center gap-2 text-xs font-medium text-foreground">
        <Icon name="Bell" className="h-4 w-4" />
        What you hear about
      </div>
      <p className="mt-1 text-[11px] text-muted-foreground">
        These settings apply to the bell, My Day and Reach. {ALWAYS_ARRIVES}
      </p>
      <ul className="mt-3 space-y-2">
        {rows.map((row) => (
          <li key={row.kind}>
            <label className="flex items-start gap-2">
              <Checkbox
                size="sm"
                className="mt-0.5"
                checked={row.enabled}
                disabled={busy !== null}
                onChange={(e) => void onToggle(row.kind, e.target.checked)}
              />
              <span className="min-w-0">
                <span className="block text-xs text-foreground">{row.label}</span>
                <span className="block text-[11px] text-muted-foreground">{row.hint}</span>
              </span>
            </label>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[11px] text-muted-foreground">
        To stop hearing about one project, open its menu in Projects and choose
        Mute project.
      </p>
      {failed && (
        <p className="mt-1 text-[11px] text-destructive" role="alert">
          That change did not save. Try again.
        </p>
      )}
    </section>
  );
}
