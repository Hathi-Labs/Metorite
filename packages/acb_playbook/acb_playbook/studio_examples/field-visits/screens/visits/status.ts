/** The stages of a visit: the options of the field `status` of data/visit.json. */
export const STATUSES = [
  { id: "planned", title: "Planned", tone: "blue", badge: "secondary", icon: "CalendarClock" },
  { id: "on site", title: "On site", tone: "amber", badge: "warning", icon: "MapPin" },
  { id: "done", title: "Done", tone: "green", badge: "success", icon: "CircleCheck" },
] as const;

export type Status = (typeof STATUSES)[number];

/** The stage of a status value. An unknown value reads as planned. */
export function statusOf(id?: string): Status {
  return STATUSES.find((s) => s.id === id) ?? STATUSES[0];
}
