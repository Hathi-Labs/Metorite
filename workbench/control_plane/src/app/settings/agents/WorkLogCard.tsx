"use client";

/**
 * Settings → Rules for AI agents → Work log of AI agents (SRV-5d, task 7396,
 * `metorite_forge.md` §23.5 C and F).
 *
 * An admin turns the work log on or off and picks the days, and sees the
 * promise under the switch. A person who cannot change it sees no card, and no
 * card shows while `FORGE_LOG_ORGS` does not hold the organization.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import SectionCard from "@/components/ui/SectionCard";
import SelectButton from "@/components/ui/SelectButton";
import { Switch } from "@/components/ui/Switch";
import { put } from "@/lib/dataCache";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  ADMIN_COPY,
  readWorkLogSetting,
  saveWorkLogSetting,
  WORK_LOG_DAYS,
  WORK_LOG_KEY,
  workLogPromise,
  type WorkLogRead,
  type WorkLogSetting,
} from "./workLogSetting";

export interface WorkLogViewProps {
  setting: WorkLogSetting;
  saving: boolean;
  /** The words of a refused save. */
  refused: string | null;
  /** The last save went through. */
  saved?: boolean;
  onChange: (on: boolean, days: number) => void;
}

export function WorkLogView({ setting, saving, refused, saved = false, onChange }: WorkLogViewProps) {
  // One line for one problem: the refusal of the last press, or why it cannot run.
  const problem = refused ?? (setting.works ? null : setting.why);
  return (
    <SectionCard id="work-log" title={ADMIN_COPY.title} description={ADMIN_COPY.what}>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <label className="flex items-center gap-2 text-sm text-foreground">
            <Switch checked={setting.on} disabled={saving} onChange={(on) => onChange(on, setting.days)} />
            {ADMIN_COPY.switch}
          </label>
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground">{ADMIN_COPY.days}</span>
            <SelectButton
              label={ADMIN_COPY.days}
              value={String(setting.days)}
              defaultValue="30"
              options={WORK_LOG_DAYS.map((n) => ({ value: String(n), label: ADMIN_COPY.dayWords(n) }))}
              onChange={(value) => onChange(setting.on, Number(value))}
              disabled={saving}
            />
          </div>
          <span role="status" className="text-xs text-muted-foreground" data-work-log-save="">
            {saving ? ADMIN_COPY.saving : saved ? ADMIN_COPY.saved : ""}
          </span>
        </div>
        {problem ? (
          <p role="alert" className="text-xs text-destructive" data-work-log-problem="">
            {problem}
          </p>
        ) : null}
        <p className="text-xs text-foreground" data-work-log-promise="">
          {workLogPromise()}
        </p>
        <p className="text-xs text-muted-foreground">{ADMIN_COPY.off}</p>
      </div>
    </SectionCard>
  );
}

export default function WorkLogCard() {
  const read = useCachedResource(WORK_LOG_KEY, readWorkLogSetting);
  const [saving, setSaving] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function change(on: boolean, days: number) {
    if (saving) return;
    setSaving(true);
    setRefused(null);
    setDone(false);
    const saved = await saveWorkLogSetting(on, days);
    if (saved.ok) put<WorkLogRead>(WORK_LOG_KEY, { kind: "ok", setting: saved.setting });
    else setRefused(saved.why);
    setDone(saved.ok);
    setSaving(false);
  }

  if (!read.data) {
    return read.error ? (
      <div className="flex items-center gap-2 text-xs text-muted-foreground" role="alert">
        <span className="min-w-0 flex-1">{ADMIN_COPY.loadFailed}</span>
        <Button size="sm" variant="secondary" onClick={read.refresh}>
          {ADMIN_COPY.tryAgain}
        </Button>
      </div>
    ) : null;
  }
  if (read.data.kind !== "ok") return null;
  return (
    <WorkLogView
      setting={read.data.setting}
      saving={saving}
      refused={refused}
      saved={done}
      onChange={(on, days) => void change(on, days)}
    />
  );
}
