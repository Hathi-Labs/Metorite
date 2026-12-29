/**
 * One-time email rules and the end date of a rule (task 7002).
 *
 * Spec: `project-docs/specs/email_app_master_plan.md` §27.4. A one-time rule
 * acts on one email, then turns itself off. The gateway keeps the state. This
 * file holds the words of the list and the fields that a save sends.
 */
import type { AutomationRule } from "./types";

/** The days that a new one-time rule gets. The gateway has the same number. */
export const ONCE_DAYS = 30;

export interface OnceBadge {
  text: "Once" | "Done" | "Ended";
  tone: "info" | "success" | "neutral";
  title: string;
}

/** A day as `YYYY-MM-DD` on the clock of this device. */
export function dayOf(at: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}`;
}

export function dayFrom(now: Date, days: number): string {
  return dayOf(new Date(now.getFullYear(), now.getMonth(), now.getDate() + days));
}

/** The last day of a saved rule, or "". The gateway reads it on the clock of
 *  the member. Without that field, this device's clock gives it. */
export function endDay(rule: AutomationRule): string {
  if (rule.ends_on) return rule.ends_on;
  const at = Date.parse(rule.expires_at ?? "");
  return Number.isNaN(at) ? "" : dayOf(new Date(at - 1000));
}

/** The badge of a rule in the list, or null for a rule with no end. */
export function onceBadge(rule: AutomationRule, now: Date): OnceBadge | null {
  if (rule.one_time && rule.used_at && !rule.enabled) {
    return {
      text: "Done", tone: "success",
      title: "This rule acted on one email and turned off. Turn it on to use it once more.",
    };
  }
  const day = endDay(rule);
  if (rule.expires_at && Date.parse(rule.expires_at) <= now.getTime()) {
    return { text: "Ended", tone: "neutral", title: `This rule ended after ${day}.` };
  }
  if (rule.one_time) {
    return {
      text: "Once", tone: "info",
      title: `This rule acts on the next email that matches, then turns off.${day ? ` It ends after ${day}.` : ""}`,
    };
  }
  return null;
}

/** Why a rule cannot run once, or null. The gateway refuses the same rules. */
export function onceBlocked(rule: AutomationRule): string | null {
  if (rule.system_type) return "A built-in rule always runs.";
  if (!rule.automated) return "This rule asks you first, so it cannot run once.";
  return null;
}

/**
 * The rule that a save sends. The end date goes only when it changed, so a save
 * of an ended rule does not fail on the old date. `enabled_was` is the switch
 * that the editor opened with, so a rule that finished meanwhile stays off.
 */
export function withOnce(opened: AutomationRule, draft: AutomationRule, day: string): AutomationRule {
  const changed = opened.id ? day !== endDay(opened) : day !== "" || !!draft.one_time;
  return {
    ...draft,
    one_time: !!draft.one_time,
    ...(changed ? { expires_on: day || null } : {}),
    ...(opened.id ? { enabled_was: opened.enabled } : {}),
  };
}
