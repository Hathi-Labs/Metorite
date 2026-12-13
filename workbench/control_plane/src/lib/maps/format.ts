/**
 * The words of a road distance and a drive time (STU-MAPS MAPS-2 D8, task 6250).
 *
 * The kit of a screen (`@cc/ui/maps`) and the chat card read these, so a route reads the same everywhere. The number
 * format is the one of the kit (`numberFormat.mjs`): Indian grouping by default. Pure: no React, no engine.
 */
import { groupedNumber } from "@/lib/numberFormat.mjs";

type NumberSystem = "indian" | "international";

/**
 * A road distance in metres as words: "850 m", "12.4 km" or "1,240 km". A value that is no number of metres comes back
 * as an empty string, so a blank field stays blank.
 */
export function formatDistance(metres: unknown, system: NumberSystem = "indian"): string {
  if (typeof metres !== "number" || !Number.isFinite(metres) || metres < 0) return "";
  if (metres < 1_000) return `${groupedNumber(Math.round(metres), system)} m`;
  const km = metres / 1_000;
  if (km < 100) return `${groupedNumber(Math.round(km * 10) / 10, system, Number.isInteger(Math.round(km * 10) / 10) ? 0 : 1)} km`;
  return `${groupedNumber(Math.round(km), system)} km`;
}

/**
 * A drive time in seconds as words: "45 s", "18 min", "2 h 5 min" or "1 d 3 h". A value that is no number of seconds
 * comes back as an empty string.
 */
export function formatDuration(seconds: unknown, system: NumberSystem = "indian"): string {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "";
  const s = Math.round(seconds);
  if (s < 60) return `${s} s`;
  const minutes = Math.round(s / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 24) return rest ? `${hours} h ${rest} min` : `${hours} h`;
  const days = Math.floor(hours / 24);
  const h = hours % 24;
  return h ? `${groupedNumber(days, system)} d ${h} h` : `${groupedNumber(days, system)} d`;
}
