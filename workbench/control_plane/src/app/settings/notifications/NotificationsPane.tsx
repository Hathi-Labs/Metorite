"use client";

/**
 * The pane of Settings → Notifications (WS-59 WN-3, `proactive_reach.md`
 * §20.4). Each control saves its own key at once, and the times save with a
 * button, because a half-typed time is no choice. The rules live in
 * `@/lib/notificationSettings`. This file draws.
 */

import { useState, type ReactNode } from "react";

import type { SectionView } from "@/app/people/lib/whatsappLink";
import { WhatsAppLinkSection, useWhatsAppLinks } from "@/app/people/components/WhatsAppLinkSection";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import { Switch } from "@/components/ui/Switch";
import { productName } from "@/lib/brand";
import {
  GROUPS,
  MAX_LIMIT,
  quietOk,
  saveNudges,
  saveSettings,
  withSwitch,
  type NotificationSettings,
  type SettingsPatch,
} from "@/lib/notificationSettings";
import UrgentOnlyOffer from "./UrgentOnlyOffer";

const CARD = "rounded-lg border border-border bg-card";

const LIMITS = Array.from({ length: MAX_LIMIT + 1 }, (_, n) => ({
  value: String(n),
  label: n === 0 ? "None" : `${n} a day`,
}));

function Section({ title, description, error, children }: {
  title: string;
  description?: string;
  error?: string | null;
  children: ReactNode;
}) {
  return (
    <section className="space-y-3">
      <div>
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        {description ? <p className="mt-0.5 text-xs text-muted-foreground">{description}</p> : null}
      </div>
      {children}
      {error ? <p role="alert" className="text-xs text-destructive">{error}</p> : null}
    </section>
  );
}

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 p-3">
      <div className="min-w-0 flex-1 basis-48">
        <p className="text-sm text-foreground">{label}</p>
        {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

/** A draft that follows the server value until the member changes it. */
function useDraft(server: string): [string, (next: string) => void] {
  const [draft, setDraft] = useState(server);
  const [seen, setSeen] = useState(server);
  if (seen !== server) {
    setSeen(server);
    setDraft(server);
  }
  return [draft, setDraft];
}

function TimeInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Input
      inputSize="sm"
      type="time"
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-32"
    />
  );
}

/** Why the switch of the messages is not here. Each sentence names what the member can do. */
function noSwitch(links: SectionView): string {
  if (links.kind === "hidden") return `Chat with ${productName()} on WhatsApp is not on for your company.`;
  return links.links.some((l) => l.tone === "success")
    ? "Messages go to your current phone, and none of your phones is the current one. Link one again."
    : "Link your phone first. Then you choose if messages may start.";
}

export default function NotificationsPane({ settings }: { settings: NotificationSettings }) {
  const links = useWhatsAppLinks();
  // The read cache wakes the page a moment after a save. Until then the saved answer
  // binds, so a second switch of one row never starts from the old value.
  const [saved, setSaved] = useState<NotificationSettings | null>(null);
  const [seen, setSeen] = useState(settings);
  if (seen !== settings) {
    setSeen(settings);
    setSaved(null);
  }
  const { effective: now, chosen, whatsapp } = saved ?? settings;
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<{ at: string; text: string } | null>(null);
  const [from, setFrom] = useDraft(now.quiet.from);
  const [to, setTo] = useDraft(now.quiet.to);
  const [briefAt, setBriefAt] = useDraft(now.brief_at);

  const run = async (at: string, act: () => Promise<string | null>): Promise<boolean> => {
    setBusy(at);
    setFailed(null);
    const text = await act();
    if (text) setFailed({ at, text });
    setBusy(null);
    return !text;
  };
  const save = (at: string, patch: SettingsPatch) => void run(at, () => saveSettings(patch, setSaved));
  const errorOf = (at: string) => (failed?.at === at ? failed.text : null);
  const reset = (at: string, patch: SettingsPatch) => (
    <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => save(at, patch)}>
      Use default
    </Button>
  );
  const quiet = { from, to };
  const quietNew = from !== now.quiet.from || to !== now.quiet.to;

  return (
    <div className="space-y-8 pb-24">
      <UrgentOnlyOffer
        settings={saved ?? settings}
        busy={busy !== null}
        error={errorOf("offer")}
        save={(patch) => run("offer", () => saveSettings(patch, setSaved))}
      />
      <Section
        title="WhatsApp"
        description={`${productName()} can message you on your own WhatsApp when something needs you.`}
        error={errorOf("whatsapp")}
      >
        {whatsapp.linked ? (
          <div className={CARD}>
            <Row
              label="Send me WhatsApp messages"
              hint={
                whatsapp.nudges
                  ? "On. Turn this off, or send STOP, to end them at any time."
                  : `Turn this on to agree that ${productName()} sends you WhatsApp messages about things that need you. You can end them at any time.`
              }
            >
              <Switch
                label="Send me WhatsApp messages"
                checked={whatsapp.nudges}
                disabled={busy !== null}
                onChange={(next) => void run("whatsapp", () => saveNudges(next))}
              />
            </Row>
          </div>
        ) : links.view ? (
          <p className="text-xs text-muted-foreground">{noSwitch(links.view)}</p>
        ) : links.error ? (
          <div className="flex flex-wrap items-center gap-2">
            <p role="alert" className="text-xs text-destructive">Your linked phones did not load.</p>
            <Button size="sm" variant="secondary" onClick={() => void links.refresh()}>Try again</Button>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Loading your linked phones…</p>
        )}
        <WhatsAppLinkSection manage />
      </Section>

      <Section
        title="What reaches you, and where"
        description="Your own reminders always come. My Day always shows everything."
        error={errorOf("channels")}
      >
        <div className={`${CARD} divide-y divide-border`}>
          <div className="flex items-center justify-end gap-4 px-3 py-2 text-xs text-muted-foreground" aria-hidden>
            <span className="w-16 text-center">WhatsApp</span>
            <span className="w-16 text-center">App</span>
          </div>
          {GROUPS.map((g) => {
            const channel = now.channels[g.id];
            const set = (side: "whatsapp" | "app") => (on: boolean) =>
              save("channels", { channels: { [g.id]: withSwitch(channel, side, on) } });
            return (
              <div key={g.id} className="flex items-center gap-4 p-3">
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-foreground">{g.label}</p>
                  <p className="text-xs text-muted-foreground">{g.hint}</p>
                </div>
                <span className="flex w-16 shrink-0 justify-center">
                  <Switch
                    label={`${g.label} on WhatsApp`}
                    checked={channel === "whatsapp" || channel === "both"}
                    disabled={busy !== null}
                    onChange={set("whatsapp")}
                  />
                </span>
                <span className="flex w-16 shrink-0 justify-center">
                  <Switch
                    label={`${g.label} in the app`}
                    checked={channel === "app" || channel === "both"}
                    disabled={busy !== null}
                    onChange={set("app")}
                  />
                </span>
              </div>
            );
          })}
        </div>
        {whatsapp.nudges ? null : (
          <p className="text-xs text-muted-foreground">
            WhatsApp messages are off, so the WhatsApp column has no effect yet.
          </p>
        )}
      </Section>

      <Section title="How often and when" error={errorOf("when")}>
        <div className={`${CARD} divide-y divide-border`}>
          <Row label="Interruptions" hint="The most in a day on each channel. Your brief and the alerts of your mail rules do not count.">
            {chosen.cap !== null ? reset("when", { cap: null }) : null}
            <SelectButton
              label="Interruptions"
              value={String(now.cap)}
              options={LIMITS}
              defaultValue={String(now.cap)}
              disabled={busy !== null}
              onChange={(v) => save("when", { cap: Number(v) })}
            />
          </Row>
          <Row
            label="Quiet hours"
            hint={quietOk(quiet) ? "Only your own reminders, urgent alerts and a brief that you set to this time come then." : "Choose two different times."}
          >
            {chosen.quiet !== null && !quietNew ? reset("when", { quiet: null }) : null}
            <TimeInput label="Quiet hours start" value={from} onChange={setFrom} />
            <span className="text-xs text-muted-foreground">to</span>
            <TimeInput label="Quiet hours end" value={to} onChange={setTo} />
            {quietNew ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy !== null || !quietOk(quiet)}
                onClick={() => save("when", { quiet })}
              >
                Save
              </Button>
            ) : null}
          </Row>
        </div>
      </Section>

      <Section title="Morning brief" error={errorOf("brief")}>
        <div className={`${CARD} divide-y divide-border`}>
          <Row label="Send me a brief" hint="One message with your day. It leaves out only a group that is off on both sides above.">
            <Switch
              label="Send me a brief"
              checked={now.brief}
              disabled={busy !== null}
              onChange={(brief) => save("brief", { brief })}
            />
          </Row>
          {now.brief ? (
            <Row label="Time of the brief">
              {chosen.brief_at !== null && briefAt === now.brief_at ? reset("brief", { brief_at: null }) : null}
              <TimeInput label="Time of the brief" value={briefAt} onChange={setBriefAt} />
              {briefAt !== now.brief_at ? (
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy !== null || briefAt === ""}
                  onClick={() => save("brief", { brief_at: briefAt })}
                >
                  Save
                </Button>
              ) : null}
            </Row>
          ) : null}
        </div>
      </Section>

      <Section title="Privacy" error={errorOf("hide")}>
        <div className={CARD}>
          <Row
            label="Hide details on WhatsApp"
            hint="A message then says only that something needs you, with no names and no text."
          >
            <Switch
              label="Hide details on WhatsApp"
              checked={now.hide}
              disabled={busy !== null}
              onChange={(hide) => save("hide", { hide })}
            />
          </Row>
        </div>
      </Section>
    </div>
  );
}
