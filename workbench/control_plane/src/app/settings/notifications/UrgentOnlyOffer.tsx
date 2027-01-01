"use client";

/**
 * The offer to keep WhatsApp for urgent items only (WN-11, task 7398,
 * `proactive_reach.md` §20.10). It stands at the top of Settings → Notifications
 * on a phone that an app notification already reached. The rule is
 * `urgentOnlyIsDue`, and "No thanks" rests for 30 days on this phone.
 *
 * It saves through the same route as the switches below it, so the member
 * undoes it there, or in the chat.
 *
 * Fence (R7): `urgentOnlyOffer.live.test.tsx` and `notificationSettings.test.ts`.
 */

import { useEffect, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Button from "@/components/ui/Button";
import {
  urgentOnlyIsDue,
  urgentOnlyPatch,
  urgentRestKey,
  type NotificationSettings,
  type SettingsPatch,
} from "@/lib/notificationSettings";
import { isPhoneNow, permissionState, reachedHere, thisDeviceEndpoint } from "@/lib/push";
import { rememberDismissal, storageOf, wasDismissedRecently } from "@/lib/shell/installPrompt";

/** True when this phone shows notifications, and the newest push to it went through. */
async function reachedThisPhone(): Promise<boolean> {
  if (!isPhoneNow() || permissionState() !== "granted") return false;
  const endpoint = await thisDeviceEndpoint();
  return endpoint ? reachedHere(endpoint) : false;
}

export default function UrgentOnlyOffer({ settings, busy, error, save }: {
  settings: NotificationSettings;
  busy: boolean;
  error: string | null;
  /** Save one change. True when it is saved. */
  save: (patch: SettingsPatch) => Promise<boolean>;
}) {
  const email = useAccess().access.email || null;
  const due = email !== null && urgentOnlyIsDue(settings);
  const [reached, setReached] = useState(false);
  /** What the member answered here. "yes" leaves one line that says what changed. */
  const [answer, setAnswer] = useState<"yes" | "no" | null>(null);

  useEffect(() => {
    if (!due || !email) return;
    if (wasDismissedRecently(storageOf("localStorage"), Date.now(), urgentRestKey(email))) return;
    let gone = false;
    void reachedThisPhone().catch(() => false).then((ok) => {
      if (!gone) setReached(ok);
    });
    return () => {
      gone = true;
    };
  }, [due, email]);

  if (answer === "yes" && !due) {
    return (
      <p role="status" className="text-xs text-muted-foreground">
        Done. WhatsApp now brings only urgent items. You can change each group below.
      </p>
    );
  }
  if (!due || !reached || answer === "no") return null;

  return (
    <section aria-label="WhatsApp for urgent items only" className="space-y-3 rounded-lg border border-border bg-card p-3">
      <div className="space-y-1">
        <h3 className="text-sm font-semibold text-foreground">Keep WhatsApp for urgent items only?</h3>
        <p className="text-xs text-muted-foreground">
          App notifications reach this phone now. Approvals, decisions and questions from an assistant stay on
          WhatsApp, and come in the app too. Everything else comes in the app only. Your morning brief does not change.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          disabled={busy}
          onClick={() => void save(urgentOnlyPatch()).then((ok) => { if (ok) setAnswer("yes"); })}
        >
          Yes, urgent only
        </Button>
        <Button
          size="sm"
          variant="ghost"
          disabled={busy}
          onClick={() => {
            if (email) rememberDismissal(storageOf("localStorage"), Date.now(), urgentRestKey(email));
            setAnswer("no");
          }}
        >
          No thanks
        </Button>
      </div>
      {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
    </section>
  );
}
