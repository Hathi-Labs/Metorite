import { productName } from "@/lib/brand";

/**
 * The words of the "How to connect" panel (WS-CAL CE-10c, task 66).
 *
 * ONE module holds them, so the panel and any other page that quotes them never drift.
 * The long guide is `docs/calendar_connect.md` (CE-14). This module keeps its steps short.
 * Docs are not served by the app, so the path shows as plain text.
 *
 * Fence: `connectGuide.test.ts` (four non-empty lists, under 20 words a sentence, no semicolon).
 */

export interface GuideList {
  id: "google-personal" | "google-workspace" | "outlook-personal" | "microsoft-365";
  title: string;
  steps: string[];
}

export const GOOGLE_ADMIN_PATH =
  `Google Admin console, Security, Access and data control, API controls, Manage third-party app access, allow ${productName()}.`;

export const ENTRA_ADMIN_PATH =
  `Entra admin centre, Enterprise applications, ${productName()}, Permissions, Grant admin consent.`;

/** The one line a member copies to the administrator of a Microsoft 365 tenant. */
export const ADMIN_NOTE =
  `Please approve the ${productName()} app for these delegated permissions: Calendars.ReadWrite, User.Read, offline_access.`;

export const GUIDE_LISTS: GuideList[] = [
  {
    id: "google-personal",
    title: "Google, personal account",
    steps: [
      "Press Connect Google Calendar.",
      "Choose your Google account.",
      "Read the permissions. Keep every box on, then press Continue.",
      `If Google says it has not verified the app, press Advanced, then Go to ${productName()}.`,
      "Wait for the first sync. Your events appear in about a minute.",
    ],
  },
  {
    id: "google-workspace",
    title: "Google Workspace, company account",
    steps: [
      "Press Connect Google Calendar and choose your work account.",
      `If Google says Access blocked, your administrator must allow ${productName()} first.`,
      "Send your administrator the path below.",
      GOOGLE_ADMIN_PATH,
      "When your administrator says it is done, press Connect Google Calendar again.",
    ],
  },
  {
    id: "outlook-personal",
    title: "Outlook, personal account (outlook.com, hotmail)",
    steps: [
      "Press Connect Outlook.",
      "Choose your Microsoft account.",
      "Press Accept on the permission page.",
      "Wait for the first sync. Your events appear in about a minute.",
    ],
  },
  {
    id: "microsoft-365",
    title: "Microsoft 365, work or school account",
    steps: [
      "Press Connect Outlook and choose your work or school account.",
      `If Microsoft says Need admin approval, your administrator must approve ${productName()} first.`,
      "Send your administrator the note below.",
      ENTRA_ADMIN_PATH,
      "When your administrator says it is done, press Connect Outlook again.",
    ],
  },
];

export const SYNC_TITLE = "What syncs which way";

export const SYNC_NOTES: string[] = [
  "Google and Outlook events come in read only. They arrive within about a minute.",
  `${productName()} tasks with a time go out to a calendar named ${productName()}.`,
  "Move one of those events there, and the task moves here.",
  "Disconnect removes the copied events. Your tasks stay.",
  "You can turn off sending your tasks in the row of the connection. Turning it off deletes nothing in Google or Outlook.",
];

export const ALSO_SYNC_TITLE = "Already connected your email?";

export const ALSO_SYNC_STEPS: string[] = [
  "Open Calendar settings.",
  "Find the row that says your mailbox is connected, and press Sync its calendar.",
  "The provider asks you to allow calendar access for the same account.",
  `A Microsoft 365 work account may need an administrator to approve ${productName()} once.`,
  "Mail and calendar stay separate. Disconnect one and the other stays connected.",
];

export const FULL_GUIDE_PATH = "docs/calendar_connect.md";
export const FULL_GUIDE_LINE = `Full guide: ${FULL_GUIDE_PATH}`;

/** Every sentence the panel shows, for the fence. */
export function guideSentences(): string[] {
  const all = [
    ...GUIDE_LISTS.flatMap((l) => l.steps),
    ...SYNC_NOTES,
    ...ALSO_SYNC_STEPS,
    ADMIN_NOTE,
  ];
  return all.flatMap((s) => s.split(/[.!?]\s+|[.!?]$/).map((p) => p.trim()).filter(Boolean));
}
