/**
 * The plain panel before the page of a provider (`onboarding.md` §12.5, OB-16c).
 *
 * `askConsent(surface)` shows what we read, what we never do without asking, and how to
 * disconnect. It answers true when the member presses Continue. The one host in `AppShell`
 * (`ConsentPanelHost`) draws the panel, so a connect button needs no dialog of its own.
 *
 * ⚠️ **Each sentence must be true for every org.** So the words name the widest access that
 * the provider may ask for. A change of a scope, or of what a disconnect deletes, changes them
 * here in the same pull request. The scopes are in `calendar_sync/google.py`,
 * `calendar_sync/outlook.py` and `kb_sources/google_drive/auth.py`.
 *
 * No chat tool reads a synced event today. The slice that adds one adds a sentence here.
 *
 * The mailbox has its own step, because Google asks for one there (task 648).
 * A Reconnect asks nothing: the member agreed before, and it stays one click (OB-16a).
 *
 * Off (`NEXT_PUBLIC_CONSENT_PANEL`), the answer is true at once and nothing draws.
 * Fence: `consent.test.ts`.
 */
import { productName } from "@/lib/brand";

export type ConsentSurface = "google_calendar" | "outlook_calendar" | "google_drive";

export interface ConsentWords {
  title: string;
  lead: string;
  /** Heading and sentence, in the order of the panel. */
  points: { id: "reads" | "writes" | "never" | "stop"; label: string; text: string }[];
  confirm: string;
}

/** The words of one surface. Pure. The owner approves them in the preview. */
export function consentWords(surface: ConsentSurface): ConsentWords {
  const us = productName();
  if (surface === "google_drive") {
    return {
      title: "Before you connect Google Drive",
      lead: "Google asks for your permission on the next page.",
      points: [
        {
          id: "reads",
          label: `What ${us} reads`,
          text: `The names of your files and folders, and who can open them. An admin of Knowledge can see this list too. ${us} reads the text of a file only in a folder that you choose. Google calls this permission "See and download all your Google Drive files".`,
        },
        { id: "never", label: "What it never does", text: `${us} never changes, moves, shares or deletes a file in your Drive.` },
        {
          id: "stop",
          label: "How to stop",
          text: `Open Knowledge, then Sources, and press Disconnect. ${us} then deletes its copy of your folder list.`,
        },
      ],
      confirm: "Continue to Google",
    };
  }
  const google = surface === "google_calendar";
  const name = google ? "Google" : "Outlook";
  return {
    title: `Before you connect ${google ? "Google Calendar" : "Outlook"}`,
    lead: `${google ? "Google" : "Microsoft"} asks for your permission on the next page.`,
    points: [
      {
        id: "reads",
        label: `What ${us} reads`,
        text: `The events of your calendars: the title, the time, the place, the notes and the guests. Only you see them in ${us}.`,
      },
      {
        id: "writes",
        label: `What ${us} writes`,
        text: `Your tasks with a time go to a calendar named ${us} in ${name}. You can turn this off.${google ? "" : ' Microsoft has one permission for this and for reading: "Have full access to your calendars".'}`,
      },
      {
        id: "never",
        label: "What it never does without you",
        text: `${us} changes no other event, sends no invite and answers no invite, unless you ask for it.`,
      },
      {
        id: "stop",
        label: "How to stop",
        text: `Open Calendar settings and choose Disconnect. The copied events leave ${us}. Your tasks stay.`,
      },
    ],
    confirm: google ? "Continue to Google" : "Continue to Microsoft",
  };
}

/** Whether a connect shows the panel first. */
export function consentPanelOn(): boolean {
  // The literal member expression, the one form Next inlines (publicFlags.test.ts).
  if (process.env.NEXT_PUBLIC_CONSENT_PANEL === "1") return true;
  // ⚠️ Development and test builds ONLY: `localStorage["cc-consent-panel"] = "1"`.
  if (process.env.NODE_ENV === "production") return false;
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem("cc-consent-panel") === "1";
  } catch {
    return false;
  }
}

// ── The one question on screen ──────────────────────────────────────────────

let asking: { surface: ConsentSurface; done: (go: boolean) => void } | null = null;
const hosts = new Set<() => void>();
const tell = () => hosts.forEach((host) => host());

export const consentAsked = (): ConsentSurface | null => asking?.surface ?? null;

/** The host listens here. With no host, a connect goes on: a question nobody draws would never end. */
export function subscribeConsent(host: () => void): () => void {
  hosts.add(host);
  return () => {
    hosts.delete(host);
    if (hosts.size === 0) answerConsent(false);
  };
}

export function answerConsent(go: boolean): void {
  const was = asking;
  asking = null;
  tell();
  was?.done(go);
}

/** True when the connect may go on. A second question ends the first one with a no. */
export function askConsent(surface: ConsentSurface): Promise<boolean> {
  if (!consentPanelOn() || hosts.size === 0) return Promise.resolve(true);
  asking?.done(false);
  return new Promise((done) => {
    asking = { surface, done };
    tell();
  });
}
