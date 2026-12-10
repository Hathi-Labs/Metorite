"use client";

/**
 * The three setting tabs of the Calendar settings window (CAL-UX-1, task 6014):
 * Working hours, Focus and breaks, AI planner. The window is `CalendarSettings.tsx`.
 * The Calendars tab is `CalendarsTab` in `CalendarConnections.tsx`.
 *
 * Every control writes the same key as the old drop-down did, through the one `onChange`
 * patch. No key and no API changed. Fence: `CalendarSettings.test.tsx`.
 */

import { useMemo, useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import SelectButton from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import type { DayTemplate, EnergyWindow, TaskSettings } from "@/app/tasks/lib/api";

import { zoneOptions } from "../lib/zoneChoices";
import { DEFAULT_PLANNING_PROMPT, hourLabel } from "./shared";

export type SettingsPatch = (patch: Partial<TaskSettings>) => void;

const DOW_LABELS = ["S", "M", "T", "W", "T", "F", "S"]; // 0=Sun … 6=Sat
const DOW_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const ENERGY_OPTIONS = [
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

function num(v: string, fallback: number): number {
  const n = parseInt(v, 10);
  return Number.isFinite(n) ? n : fallback;
}

/** One setting: its name and control on a row, and at most one line of help under it. */
export function Field({
  label,
  help,
  children,
}: {
  label: string;
  help?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="border-b border-border py-3 last:border-b-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5">
        <span className="min-w-0 text-sm text-foreground">{label}</span>
        <span className="flex shrink-0 items-center gap-2">{children}</span>
      </div>
      {help ? <p className="mt-1 text-xs text-muted-foreground">{help}</p> : null}
    </div>
  );
}

function SectionHead({ title, onAdd, addLabel }: { title: string; onAdd?: () => void; addLabel?: string }) {
  return (
    <div className="mb-1 mt-4 flex items-center justify-between">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h3>
      {onAdd ? (
        <Button type="button" variant="text" size="sm" icon="Plus" onClick={onAdd}>
          {addLabel ?? "Add"}
        </Button>
      ) : null}
    </div>
  );
}

/** A clock-hour menu: "7 AM", "12 PM", "10 PM". */
export function HourSelect({
  label,
  value,
  onChange,
  min = 0,
  max = 24,
  fallback,
}: {
  label: string;
  value: number | undefined;
  onChange: (h: number) => void;
  min?: number;
  max?: number;
  fallback: number;
}) {
  const options = [];
  for (let h = min; h <= max; h++) options.push({ value: String(h), label: hourLabel(h) });
  return (
    <SelectButton
      label={label}
      value={String(value ?? fallback)}
      options={options}
      onChange={(v) => onChange(parseInt(v, 10))}
      widthClass="w-24"
      layer="top"
      align="end"
    />
  );
}

function HourRange({
  label,
  start,
  end,
  onStart,
  onEnd,
  startFallback,
  endFallback,
}: {
  label: string;
  start: number | undefined;
  end: number | undefined;
  onStart: (h: number) => void;
  onEnd: (h: number) => void;
  startFallback: number;
  endFallback: number;
}) {
  return (
    <span className="flex items-center gap-1.5">
      <HourSelect label={`${label}, from`} value={start} min={0} max={23} fallback={startFallback} onChange={onStart} />
      <span className="text-muted-foreground">to</span>
      <HourSelect label={`${label}, to`} value={end} min={1} max={24} fallback={endFallback} onChange={onEnd} />
    </span>
  );
}

function NumberField({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (n: string) => void;
}) {
  return (
    <>
      <Input
        type="number"
        inputSize="sm"
        aria-label={label}
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-20 text-right"
      />
      <span className="w-10 text-xs text-muted-foreground">{unit}</span>
    </>
  );
}

// ── Recurring windows: Block on one tab, Focus on the other ─────────────────

function WindowList({
  kind,
  settings,
  onChange,
}: {
  kind: DayTemplate["kind"];
  settings: TaskSettings;
  onChange: SettingsPatch;
}) {
  const all = settings.dayTemplates ?? [];
  const mine = all.map((t, index) => ({ t, index })).filter((x) => x.t.kind === kind);
  const set = (next: DayTemplate[]) => onChange({ dayTemplates: next });
  const patch = (i: number, p: Partial<DayTemplate>) => set(all.map((t, idx) => (idx === i ? { ...t, ...p } : t)));
  const toggleDay = (i: number, d: number) => {
    const cur = all[i].days ?? [];
    patch(i, { days: cur.includes(d) ? cur.filter((x) => x !== d) : [...cur, d].sort((a, b) => a - b) });
  };
  const isBlock = kind === "block";
  return (
    <>
      <SectionHead
        title={isBlock ? "Blocked time" : "Focus windows"}
        addLabel="Add"
        onAdd={() => set([...all, { days: [], start_hour: 12, end_hour: 13, kind, label: "", theme: "" }])}
      />
      <p className="mb-2 text-xs text-muted-foreground">
        {isBlock ? "Time with no tasks, such as gym or school run." : "Time kept for one kind of work, such as calls."}
      </p>
      {mine.length === 0 ? (
        <p className="text-xs text-muted-foreground">None yet.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {mine.map(({ t, index: i }) => (
            <li key={i} className="rounded-md border border-border bg-background/50 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  inputSize="sm"
                  aria-label="Name"
                  value={t.label}
                  onChange={(e) => patch(i, { label: e.target.value })}
                  placeholder={isBlock ? "Gym, school run" : "Deep work"}
                  className="min-w-0 flex-1"
                />
                {!isBlock && (
                  <Input
                    inputSize="sm"
                    aria-label="Kind of work"
                    value={t.theme}
                    onChange={(e) => patch(i, { theme: e.target.value })}
                    placeholder="Calls, writing"
                    className="min-w-0 flex-1"
                  />
                )}
                <HourRange
                  label={t.label || (isBlock ? "Blocked time" : "Focus window")}
                  start={t.start_hour}
                  end={t.end_hour}
                  onStart={(h) => patch(i, { start_hour: h })}
                  onEnd={(h) => patch(i, { end_hour: h })}
                  startFallback={9}
                  endFallback={10}
                />
                <Button
                  type="button"
                  variant="text"
                  size="icon-sm"
                  aria-label="Remove"
                  onClick={() => set(all.filter((_, idx) => idx !== i))}
                >
                  <Icon name="Trash2" className="h-4 w-4" />
                </Button>
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-1">
                {DOW_LABELS.map((d, di) => (
                  <Button
                    key={di}
                    type="button"
                    variant="secondary"
                    size="icon-sm"
                    selected={(t.days ?? []).includes(di)}
                    aria-pressed={(t.days ?? []).includes(di)}
                    aria-label={DOW_NAMES[di]}
                    onClick={() => toggleDay(i, di)}
                    className="h-7 w-7 text-xs"
                  >
                    {d}
                  </Button>
                ))}
                <span className="ml-1 text-xs text-muted-foreground">
                  {(t.days ?? []).length === 0 ? "Every day" : ""}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

// ── Tab: Working hours ──────────────────────────────────────────────────────

export function WorkingHoursTab({ settings, onChange }: { settings: TaskSettings; onChange: SettingsPatch }) {
  const zones = useMemo(() => zoneOptions(settings.timezone), [settings.timezone]);
  // Lunch is "on" only when a valid window is stored (end > start). Off stores 0–0, as before.
  const lunchOn =
    settings.lunchStartHour != null && settings.lunchEndHour != null && settings.lunchEndHour > settings.lunchStartHour;
  return (
    <div>
      <Field label="Time zone" help="Your day, reminders and morning summary follow this zone.">
        <SelectButton
          label="Time zone"
          value={settings.timezone || "UTC"}
          options={zones}
          onChange={(zone) => onChange({ timezone: zone })}
          widthClass="w-56"
          filterAbove={8}
          layer="top"
          align="end"
        />
      </Field>
      <Field label="Working hours" help="The AI planner places work in these hours. You can still book any time.">
        <HourRange
          label="Working hours"
          start={settings.dayStartHour}
          end={settings.dayEndHour}
          onStart={(h) => onChange({ dayStartHour: h })}
          onEnd={(h) => onChange({ dayEndHour: h })}
          startFallback={7}
          endFallback={22}
        />
      </Field>
      <Field label="Lunch" help="The planner does not book over it.">
        {lunchOn && (
          <HourRange
            label="Lunch"
            start={settings.lunchStartHour ?? 13}
            end={settings.lunchEndHour ?? 14}
            onStart={(h) => onChange({ lunchStartHour: h })}
            onEnd={(h) => onChange({ lunchEndHour: h })}
            startFallback={13}
            endFallback={14}
          />
        )}
        <Switch
          checked={lunchOn}
          label="Protect a lunch break"
          onChange={(on) =>
            onChange(on ? { lunchStartHour: 13, lunchEndHour: 14 } : { lunchStartHour: 0, lunchEndHour: 0 })
          }
        />
      </Field>
      <WindowList kind="block" settings={settings} onChange={onChange} />
    </div>
  );
}

// ── Tab: Focus and breaks ───────────────────────────────────────────────────

export function FocusTab({ settings, onChange }: { settings: TaskSettings; onChange: SettingsPatch }) {
  const wins = settings.energyWindows ?? [];
  const setWin = (i: number, patch: Partial<EnergyWindow>) =>
    onChange({ energyWindows: wins.map((w, idx) => (idx === i ? { ...w, ...patch } : w)) });
  return (
    <div>
      <Field label="Focus hours each day" help="How much deep work the planner puts in one day.">
        <NumberField
          label="Focus hours each day"
          value={Math.round((settings.dailyCapacityMins / 60) * 10) / 10}
          min={0}
          max={16}
          step={0.5}
          unit="hours"
          onChange={(v) => onChange({ dailyCapacityMins: Math.round(num(v, 6) * 60) })}
        />
      </Field>
      <Field label="Break after focus" help="Minutes of focus before a break. Zero means no breaks.">
        <NumberField
          label="Break after focus"
          value={settings.maxFocusRunMins}
          min={0}
          max={240}
          step={15}
          unit="min"
          onChange={(v) => onChange({ maxFocusRunMins: num(v, 90) })}
        />
      </Field>
      <Field label="Break length">
        <NumberField
          label="Break length"
          value={settings.breakMins}
          min={5}
          max={60}
          step={5}
          unit="min"
          onChange={(v) => onChange({ breakMins: num(v, 10) })}
        />
      </Field>
      <Field label="Gap between blocks" help="Free minutes the planner leaves between two tasks.">
        <NumberField
          label="Gap between blocks"
          value={settings.bufferMins}
          min={0}
          max={60}
          step={5}
          unit="min"
          onChange={(v) => onChange({ bufferMins: num(v, 0) })}
        />
      </Field>

      <SectionHead
        title="Energy windows"
        onAdd={() => onChange({ energyWindows: [...wins, { start_hour: 9, end_hour: 12, energy: "high" }] })}
      />
      <p className="mb-2 text-xs text-muted-foreground">
        The planner puts hard work in your high-energy hours and admin in low ones.
      </p>
      {wins.length === 0 ? (
        <p className="text-xs text-muted-foreground">None yet.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {wins.map((w, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-background/50 p-3">
              <HourRange
                label="Energy window"
                start={w.start_hour}
                end={w.end_hour}
                onStart={(h) => setWin(i, { start_hour: h })}
                onEnd={(h) => setWin(i, { end_hour: h })}
                startFallback={9}
                endFallback={12}
              />
              <SelectButton
                label="Energy"
                value={w.energy}
                options={ENERGY_OPTIONS}
                onChange={(v) => setWin(i, { energy: v as EnergyWindow["energy"] })}
                widthClass="w-28"
                layer="top"
              />
              <Button
                type="button"
                variant="text"
                size="icon-sm"
                aria-label="Remove"
                className="ml-auto"
                onClick={() => onChange({ energyWindows: wins.filter((_, idx) => idx !== i) })}
              >
                <Icon name="Trash2" className="h-4 w-4" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      <WindowList kind="focus" settings={settings} onChange={onChange} />
    </div>
  );
}

// ── Tab: AI planner ─────────────────────────────────────────────────────────

export function PlannerTab({ settings, onChange }: { settings: TaskSettings; onChange: SettingsPatch }) {
  const [showDefault, setShowDefault] = useState(false);
  const usingDefault = !(settings.planningPrompt ?? "").trim();
  return (
    <div>
      <div className="py-3">
        <label htmlFor="cal-planning-prompt" className="text-sm text-foreground">
          How should the AI plan your day?
        </label>
        <p className="mb-2 mt-1 text-xs text-muted-foreground">
          The planner follows this each time you rebuild your day. Leave it empty to use the default.
        </p>
        <Textarea
          id="cal-planning-prompt"
          value={settings.planningPrompt ?? ""}
          onChange={(e) => onChange({ planningPrompt: e.target.value })}
          placeholder="For example: deep work in the morning, calls after lunch, light Fridays."
          rows={5}
          className="w-full resize-y"
        />
        <Button
          type="button"
          variant="text"
          size="sm"
          icon={showDefault ? "ChevronDown" : "ChevronRight"}
          className="mt-1"
          onClick={() => setShowDefault((v) => !v)}
        >
          {usingDefault ? "See the default in use" : "See the default"}
        </Button>
        {showDefault && (
          <p className="mt-1 rounded-md border border-border bg-background/60 p-3 text-xs leading-relaxed text-muted-foreground">
            {DEFAULT_PLANNING_PROMPT}
          </p>
        )}
      </div>
      <Field label="Return unfinished tasks to my list each morning" help="Their times clear, so you plan them again.">
        <Switch
          checked={settings.autoRollover}
          label="Return unfinished tasks to my list each morning"
          onChange={(on) => onChange({ autoRollover: on })}
        />
      </Field>
    </div>
  );
}
