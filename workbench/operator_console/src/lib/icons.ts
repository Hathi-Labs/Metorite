// One icon for one act, on each page (operator_console_redesign.md §4.4 rule 8).
//
// The KEY names the act or the thing, never the picture. So a page asks for
// "suspend", and two pages can never draw two icons for one act. Each value is
// the path of a 24 × 24 line icon that draws in `currentColor`.

const RING = "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20";
const PERSON = "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8";

export const ICONS = {
  // The four entries.
  customers: "M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18ZM10 6h4M10 10h4M10 14h4M10 18h4",
  money: "M3 3v18h18M7 15l4-5 3 3 5-7",
  ai: "M6 6h12v12H6ZM10 10h4v4h-4ZM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4",
  team: "M16 20v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 10a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 20v-2a4 4 0 0 0-3-3.9M16 2.1a4 4 0 0 1 0 7.8",
  // The things.
  tier: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4",
  credits: `${RING}M9 8h6M9 11h6M9 8c5 0 5 6 0 6l4 4`,
  seat: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
  // The roles. A super admin takes the crown of `owner`, and an editor the pencil.
  admin: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z",
  viewer: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6",
  form: "M6 2h9l5 5v15H6ZM14 2v6h6M9 13h6M9 17h6",
  // The modules of the app, on the Usage tab (`moduleIcon` in peopleUse.ts).
  chat: "M21 12a8 8 0 0 1-11.8 7L4 20.5l1.5-4.7A8 8 0 1 1 21 12",
  projects: "M6 3h12a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3h-12a3 3 0 0 1-3-3v-12a3 3 0 0 1 3-3M8 7.5v9M12 7.5v4M16 7.5v6.5",
  apps: "M5 3h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-3a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2M16 3h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-3a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2M5 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-3a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2M16 14h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-3a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2",
  crm: "M12 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9M4 21a8 8 0 0 1 16 0",
  email: "M5 4h14a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3h-14a3 3 0 0 1-3-3v-10a3 3 0 0 1 3-3M3 7l7.6 5.4a2.4 2.4 0 0 0 2.8 0L21 7",
  workflows: "M5 3h4a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2M15 13h4a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-4a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2M7 11v3a3 3 0 0 0 3 3h3",
  calendar: "M6 4h12a3 3 0 0 1 3 3v11a3 3 0 0 1-3 3h-12a3 3 0 0 1-3-3v-11a3 3 0 0 1 3-3M3 10h18M8 2v4M16 2v4",
  tasks: "M7 3h10a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4h-10a4 4 0 0 1-4-4v-10a4 4 0 0 1 4-4M8 12l3 3 5-6",
  notes: "M7 3h10a2 2 0 0 1 2 2v10l-6 6H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M19 15h-4a2 2 0 0 0-2 2v4M9 8h6M9 12h3",
  files: "M5 4h4l3 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2",
  book: "M12 6c-2-1.5-5-2-9-2v14c4 0 7 .5 9 2 2-1.5 5-2 9-2V4c-4 0-7 .5-9 2v14",
  other: "M5 12h.01M12 12h.01M19 12h.01",
  // The acts of the table in §4.4.
  edit: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z",
  add: "M12 5v14M5 12h14",
  suspend: `${RING}M10 15V9M14 15V9`,
  resume: `${RING}M10 8l6 4-6 4Z`,
  cancel: `${RING}M4.9 4.9l14.2 14.2`,
  refresh: "M21 12a9 9 0 1 1-2.6-6.4L21 8M21 3v5h-5",
  plan: "M2 5h20v14H2ZM2 10h20",
  giveSeat: `${PERSON}M16 11l2 2 4-4`,
  releaseSeat: `${PERSON}M22 11h-6`,
  removePerson: `${PERSON}M17 8l5 5M22 8l-5 5`,
  delete: "M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6",
  key: "M15.5 7.5l2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4M21 2l-9.6 9.6M7.5 21a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11",
  owner: "M11.562 3.266a.5.5 0 0 1 .876 0L15.39 8.87a1 1 0 0 0 1.516.294L21.183 5.5a.5.5 0 0 1 .798.519l-2.834 10.246a1 1 0 0 1-.956.734H5.81a1 1 0 0 1-.957-.734L2.02 6.02a.5.5 0 0 1 .798-.519l4.276 3.664a1 1 0 0 0 1.516-.294zM5 21h14",
  signOut: "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9",
  // The controls.
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14M20 20l-4-4",
  help: `${RING}M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01`,
  close: "M18 6 6 18M6 6l12 12",
  confirm: "M20 6 9 17l-5-5",
  up: "M12 19V5M5 12l7-7 7 7",
  down: "M12 5v14M19 12l-7 7-7-7",
  test: "M7 4l12 8-12 8Z",
  more: "M6 9l6 6 6-6",
  copy: "M9 9h12v12H9ZM5 15H3V3h12v2",
  open: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  unlock: "M5 11h14v10H5ZM8 11V7a4 4 0 0 1 7.5-2",
  light: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  dark: "M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8Z",
} as const;

export type IconName = keyof typeof ICONS;
