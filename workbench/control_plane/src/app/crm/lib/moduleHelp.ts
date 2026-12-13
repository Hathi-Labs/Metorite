// ── What each CRM module is for (task 6300, CRX-HELP) ──────────────────────
//
// The ONE words file. A new company does not know what a lead, a deal, a
// pipeline, a stage, a win chance or "weighted" means. Every module page says
// what it is for in one line, a popover says more, and a few tips explain the
// terms (owner, 2026-12-13).
//
// ⚠️ The words take the org's names. An admin can rename the four record types
// (`recordNames.ts`, `GET /crm/mode` `labels`), so no sentence here writes
// "Deals" or "Lead" as a literal. They read `HelpNames`, built from the same
// `labels` that `viewLabel` and `sourceSingular` read. A custom module brings
// its own label, its own singular label and, when it has one, its description.
//
// Pure, so `moduleHelp.test.ts` holds each rule without a browser.

import type { EntitySlug } from "./types";
import { ENTITY_NOUN, viewLabel, type SourceLabels } from "./views";

/** Every kind of module page that has words. */
export type HelpKind =
  | "leads"
  | "contacts"
  | "organizations"
  | "deals"
  | "module"
  | "reports"
  | "forms"
  | "dashboard";

export const HELP_KINDS: readonly HelpKind[] = [
  "leads",
  "contacts",
  "organizations",
  "deals",
  "module",
  "reports",
  "forms",
  "dashboard",
];

/** The terms that the glossary explains. */
export type TermId = "pipeline" | "stage" | "win-chance" | "weighted" | "convert" | "qualified" | "owner";

export const TERM_IDS: readonly TermId[] = [
  "pipeline",
  "stage",
  "win-chance",
  "weighted",
  "convert",
  "qualified",
  "owner",
];

/** One record type, with the org's names. */
export type HelpName = { plural: string; singular: string };
export type HelpNames = Record<EntitySlug, HelpName>;

/** The names of the four core record types, from the org's own labels. */
export function helpNames(labels?: SourceLabels | null): HelpNames {
  const out = {} as HelpNames;
  for (const slug of Object.keys(ENTITY_NOUN) as EntitySlug[]) {
    const plural = viewLabel(slug, labels);
    const stored = labels?.[slug]?.singular_label;
    const hasSingular = typeof stored === "string" && stored.trim() !== "";
    // A rename with a list name only stores no singular (CRM-Z10b, RecordNamesCard), and
    // `sourceSingular` then gives the plural. Take the singular from the plural, as a custom module does.
    const storedPlural = labels?.[slug]?.label;
    out[slug] = {
      plural,
      singular: hasSingular
        ? stored.trim()
        : typeof storedPlural === "string" && storedPlural.trim() !== ""
          ? singularOfPlural(plural)
          : ENTITY_NOUN[slug],
    };
  }
  return out;
}

/** What a custom module brings: its labels, and its description when it has one. */
export type OwnHelp = { label: string; singular?: string | null; description?: string | null };

export type HelpTerm = { id: TermId; term: string; text: string };

export type ModuleHelp = {
  kind: HelpKind;
  /** One line, for the muted text under the view bar. */
  purpose: string;
  /** Three or four sentences, for the popover. */
  what: string;
  /** The words of the link: "What is a deal?". */
  question: string;
  /** The first step, for an empty list. It never repeats the purpose line above it. */
  empty: string;
  /** One record, for the add button: "deal" gives "New deal". */
  noun: string;
  /** The terms that bear on this module, with their words. */
  terms: HelpTerm[];
  /** What the assistant is asked, when the member presses "Ask the assistant". */
  ask: string;
};

/** A name inside a sentence: "Deals" reads "deals", and an acronym stays. */
export function inSentence(name: string): string {
  const trimmed = name.trim();
  return trimmed === trimmed.toUpperCase() ? trimmed : trimmed.toLowerCase();
}

/** True when the first word starts with a vowel SOUND: "an hour", "a unit". */
function takesAn(word: string): boolean {
  const w = word.trim().toLowerCase();
  if (/^(hour|honest|honou?r|heir)/.test(w)) return true;
  if (/^(uni|use|usu|uti|eu|one|once|ubiq|ura|uri|uten)/.test(w)) return false;
  return /^[aeiou]/.test(w);
}

/** "a deal", "an opportunity". */
export function withArticle(name: string): string {
  const word = inSentence(name);
  return `${takesAn(word) ? "an" : "a"} ${word}`;
}

/** The sentence of one term, in the org's names. */
export function termText(id: TermId, names: HelpNames, kind?: HelpKind): string {
  const deal = inSentence(names.deals.singular);
  const lead = inSentence(names.leads.singular);
  const contact = inSentence(names.contacts.singular);
  const company = inSentence(names.organizations.singular);
  switch (id) {
    case "pipeline":
      return `A pipeline is the road that ${withArticle(names.deals.singular)} travels, from the first talk to won or lost. It is a row of stages. You can have more than one pipeline, for example one for new customers and one for renewals.`;
    case "stage":
      if (kind === "leads") {
        return `A stage is one step in qualifying ${withArticle(names.leads.singular)}, such as Contacted. ${capital(inSentence(names.leads.plural))} show it as their status. You move ${withArticle(names.leads.singular)} to the next stage as you learn more.`;
      }
      if (kind === "module") {
        return "A stage is one step of a record in this list. You move a record to the next stage as the work moves forward.";
      }
      return `A stage is one step on a pipeline, such as Proposal. You move ${withArticle(names.deals.singular)} to the next stage as the sale moves forward.`;
    case "win-chance":
      return `How likely you think ${withArticle(names.deals.singular)} is to close, as a percent. Each stage has its own percent. A stage near the start is low, and a stage near the end is high.`;
    case "weighted":
      return `The amount of ${withArticle(names.deals.singular)} times its win chance. ${capital(withArticle(names.deals.singular))} of 100,000 at 50% counts as 50,000 weighted. The weighted total is a more careful forecast than the plain total.`;
    case "convert":
      return `Converting ${withArticle(names.leads.singular)} can create or link ${withArticle(names.contacts.singular)}, ${withArticle(names.organizations.singular)} and ${withArticle(names.deals.singular)} in one step. The ${lead} is marked converted, and it keeps a link to what it became.`;
    case "qualified":
      return `${capital(withArticle(names.leads.singular))} is qualified when you have checked that it is a good fit: a real need, a budget and a reason to buy soon. Convert ${withArticle(names.leads.singular)} only after you qualify it.`;
    case "owner":
      return "The team member who looks after a record. Filter by owner to see only your own work.";
  }
}

const TERM_LABEL: Record<TermId, string> = {
  pipeline: "Pipeline",
  stage: "Stage",
  "win-chance": "Win chance",
  weighted: "Weighted",
  convert: "Convert",
  qualified: "Qualified",
  owner: "Owner",
};

/** The terms of one module kind, in the order that reads best. */
const KIND_TERMS: Record<HelpKind, readonly TermId[]> = {
  leads: ["qualified", "convert", "stage", "owner"],
  contacts: ["owner", "convert"],
  organizations: ["owner", "convert"],
  deals: ["pipeline", "stage", "win-chance", "weighted", "owner"],
  module: ["stage", "owner"],
  reports: ["pipeline", "win-chance", "weighted", "stage"],
  forms: ["qualified", "convert", "owner"],
  dashboard: ["pipeline", "weighted", "win-chance", "owner"],
};

/** One term with its label and its words. */
export function termOf(id: TermId, names: HelpNames, kind?: HelpKind): HelpTerm {
  return { id, term: TERM_LABEL[id], text: termText(id, names, kind) };
}

/** The whole glossary, in the org's names. */
export function glossary(names: HelpNames): HelpTerm[] {
  return TERM_IDS.map((id) => termOf(id, names));
}

/**
 * The words of one module kind. `names` holds the org's record names. A custom
 * module also passes `own`: its label, its singular label and its description.
 */
export function moduleHelp(
  kind: HelpKind,
  names: HelpNames,
  own?: OwnHelp | null,
  opts: { mirror?: boolean } = {},
): ModuleHelp {
  const leads = inSentence(names.leads.plural);
  const lead = inSentence(names.leads.singular);
  const contacts = inSentence(names.contacts.plural);
  const contact = inSentence(names.contacts.singular);
  const companies = inSentence(names.organizations.plural);
  const company = inSentence(names.organizations.singular);
  const deals = inSentence(names.deals.plural);
  const deal = inSentence(names.deals.singular);

  let purpose: string;
  let what: string;
  let question: string;
  let noun: string;
  let empty: string;
  switch (kind) {
    case "leads":
      purpose = `Possible buyers that you have not checked yet. Qualify ${withArticle(names.leads.singular)}, then convert it.`;
      what = `${capital(withArticle(names.leads.singular))} is someone who might buy. You have not yet checked that they are a good fit. When you qualify ${withArticle(names.leads.singular)}, you convert it. That can create or link ${withArticle(names.contacts.singular)}, ${withArticle(names.organizations.singular)} and ${withArticle(names.deals.singular)}. ${capital(withArticle(names.leads.singular))} that will not buy is marked lost, so it stays out of your way.`;
      question = `What is ${withArticle(names.leads.singular)}?`;
      noun = inSentence(names.leads.singular);
      empty = `Add your first ${lead} by hand, or put a web form on your site and let ${leads} arrive on their own.`;
      break;
    case "contacts":
      purpose = `The people you talk to, at your customers and at businesses that may become customers.`;
      what = `${capital(withArticle(names.contacts.singular))} is one person, with an email, a phone number and a role. Each ${contact} can belong to ${withArticle(names.organizations.singular)}. One ${company} can have many ${contacts}, and one ${contact} can be on many ${deals}.`;
      question = `What is ${withArticle(names.contacts.singular)}?`;
      noun = inSentence(names.contacts.singular);
      empty = `Add the people you talk to. You also get a ${contact} each time you convert ${withArticle(names.leads.singular)}.`;
      break;
    case "organizations":
      purpose = `The businesses you sell to. Each ${company} gathers its people and its ${deals} in one place.`;
      what = `${capital(withArticle(names.organizations.singular))} is a business. It holds the ${contacts} who work there and the ${deals} you run with it. You often get ${withArticle(names.organizations.singular)} when you convert ${withArticle(names.leads.singular)}. Open one to see everything about that business.`;
      question = `What is ${withArticle(names.organizations.singular)}?`;
      noun = inSentence(names.organizations.singular);
      empty = `Add the businesses you sell to. You also get a ${company} each time you convert ${withArticle(names.leads.singular)}.`;
      break;
    case "deals":
      purpose = `The sales you are trying to win, with the amount and the stage of each one.`;
      what = `${capital(withArticle(names.deals.singular))} is one possible sale, with an amount and a close date. It moves along the stages of a pipeline, from the first talk to won or lost. It links to the ${contact} and the ${company} it is for. Most ${deals} start when you convert ${withArticle(names.leads.singular)}.`;
      question = `What is ${withArticle(names.deals.singular)}?`;
      noun = inSentence(names.deals.singular);
      empty = `Add ${withArticle(names.deals.singular)} for each sale you are chasing. Then move it along the stages as it goes.`;
      break;
    case "module": {
      const plural = inSentence(own?.label ?? "records");
      const singularName = ownSingular(own);
      const singular = inSentence(singularName);
      const description = own?.description?.trim() ?? "";
      purpose = description || `Your own list of ${plural}, with stages.`;
      what = description
        ? `${description} Each ${singular} moves from stage to stage on the board. You can also see them as a list. Only your company has this module.`
        : `${capital(withArticle(singularName))} is one record in a list that your company made. Each ${singular} moves from stage to stage on the board. You can also see them as a list. Only your company has this module.`;
      question = `What is ${withArticle(singularName)}?`;
      noun = singular;
      empty = `Add your first ${singular}, then move it from stage to stage.`;
      break;
    }
    case "reports":
      purpose = "Pick a pipeline to see its numbers, and open a line to see the records behind it.";
      what = `Reports add up your ${deals} so you do not have to. The forecast shows what the open ${deals} may bring, weighted by their win chance. The funnel shows how many ${leads} reach each step. Pick a pipeline to see its own numbers.`;
      question = "What are reports?";
      noun = "report";
      empty = `Reports fill in as you add ${deals}.`;
      break;
    case "forms":
      purpose = `Forms for your website. Each answer becomes ${withArticle(names.leads.singular)} here.`;
      what = `A form collects the details of a visitor, such as a name and an email. Each answer arrives as a new ${lead}, so nobody has to type it in. Put a form on your site, then work the ${leads} that come in. Qualify the good ones and convert them.`;
      question = "What is a form?";
      noun = "form";
      empty = "Make your first form, then put it on your website.";
      break;
    case "dashboard":
      purpose = `Where your sales stand today: ${deals}, ${leads} and what needs you next.`;
      what = `The dashboard is the first page of the CRM. It shows your open ${deals}, your new ${leads} and the work due next. Use it to see where to start. Open a module from the CRM views to go deeper.`;
      question = "What is the dashboard?";
      noun = "dashboard";
      empty = `Add ${withArticle(names.leads.singular)} or ${withArticle(names.deals.singular)} to get started.`;
      break;
  }
  // Mirror mode: Zoho owns the records, so no advice to add, move, convert or use a form.
  const core = { leads, contacts, organizations: companies, deals } as const;
  const mirrorWhat: Partial<Record<HelpKind, string>> = {
    leads: `${capital(withArticle(names.leads.singular))} is someone who might buy, before you know if they are a good fit.`,
    contacts: `${capital(withArticle(names.contacts.singular))} is one person, with an email, a phone number and a role. One ${contact} can be on many ${deals}.`,
    organizations: `${capital(withArticle(names.organizations.singular))} is a business. It holds the ${contacts} who work there and the ${deals} you run with it.`,
    deals: `${capital(withArticle(names.deals.singular))} is one possible sale, with an amount and a close date. It moves along the stages of a pipeline, from the first talk to won or lost.`,
  };
  let hiddenTerms: TermId[] = [];
  if (opts.mirror && kind in core) {
    const plural = core[kind as keyof typeof core];
    const zoho = `${capital(plural)} come from your Zoho CRM.`;
    purpose = `${zoho} Change them in Zoho, and they update here.`;
    what = `${mirrorWhat[kind]} These ${plural} come from your Zoho CRM. You read them here. You change them in Zoho, and they update here.`;
    empty = `Your ${plural} come from your Zoho CRM. Change them in Zoho, and they update here.`;
    hiddenTerms = ["convert", "qualified"];
  }
  return {
    kind,
    purpose,
    what,
    question,
    noun,
    empty,
    terms: KIND_TERMS[kind].filter((id) => !hiddenTerms.includes(id)).map((id) => termOf(id, names, kind)),
    ask: `${question.replace(/\?$/, "")} in the CRM, and how do I use it? Explain it in plain words.`,
  };
}

/**
 * The singular name of a custom module. The gateway gives a new module the name
 * you typed as both labels, so "Site surveys" has no singular of its own. Then
 * the plural loses its last "s", so the link reads "What is a site survey?".
 */
export function ownSingular(own?: OwnHelp | null): string {
  const label = own?.label?.trim() || "record";
  const singular = own?.singular?.trim();
  if (singular && singular.toLowerCase() !== label.toLowerCase()) return singular;
  const guess = singularOfPlural(label);
  return guess !== label ? guess : singular || label;
}

/** The singular of a plural list name: "Opportunities" gives "Opportunity". */
export function singularOfPlural(plural: string): string {
  const label = plural.trim();
  if (/[^aeiou]ies$/i.test(label)) return label.slice(0, -3) + "y";
  if (/[^s]s$/i.test(label)) return label.slice(0, -1);
  return label;
}

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

// ── Set up the CRM in a chat (CRM-SET SET-2, task 6265) ────────────────────
//
// The start panel, the "Set up my CRM" entry points and the Next steps cards
// take their words from here, in the org's names. Nothing is final, every step
// can be undone, and no word here scores the member or shows a red state
// (`crm_conversational.md` §15.2 "Words").

/** The first message of the ONE setup thread. Each entry point sends it. */
export const SETUP_ASK = "Set up my CRM.";

/**
 * The ask of "Ask Mira to improve my setup". It is a different ask from the first setup:
 * the CRM already has pipelines, so Mira shows ONE change at a time, before and after
 * (`crm_conversational.md` §15.2). It must never start the first-setup flow again.
 */
export const IMPROVE_ASK =
  "I want to improve my CRM setup. Look at my pipelines, and suggest one change at a time. Show each change as before and after.";

/** The id of each Next steps card. */
export type NextStepId = "first-lead" | "old-customers" | "products";

export type NextStep = {
  id: NextStepId;
  /** The title of the card, and the label of its button. */
  title: string;
  /** One line. It says what the step is, and how long it takes. */
  line: string;
  /** What the assistant is asked when the member presses the card. */
  ask: string;
};

export type SetupWords = {
  title: string;
  line: string;
  /** The primary button. */
  setUp: string;
  /** The quiet button that closes the panel for good. */
  self: string;
  /** The reassurance under the buttons. */
  note: string;
  /** The entry point of CRM Home and of the settings. */
  improve: string;
  /** The title of the Next steps region. */
  nextTitle: string;
  nextLine: string;
  /** The label of the button that puts a Next steps card away. */
  dismiss: string;
};

/** The words of the start panel, the entry points and the Next steps cards. */
export function setupWords(names: HelpNames): SetupWords {
  const leads = inSentence(names.leads.plural);
  const deals = inSentence(names.deals.plural);
  return {
    title: "Set up your CRM by chatting",
    line: `Tell Mira what you sell and to whom. She suggests your sales path and the steps of your ${deals}. You check it, and then she makes it.`,
    setUp: "Set up my CRM",
    self: "I'll set it up myself",
    note: `Nothing is final, and you can undo the setup for 7 days. The CRM works without it, and your ${leads} can wait.`,
    improve: "Ask Mira to improve my setup",
    nextTitle: "Next steps",
    nextLine: "Each one takes a minute or two. Do them in any order, or skip them.",
    dismiss: "Not now",
  };
}

/** The Next steps cards, in the org's names. */
export function nextSteps(names: HelpNames): NextStep[] {
  const lead = inSentence(names.leads.singular);
  const company = inSentence(names.organizations.plural);
  return [
    {
      id: "first-lead",
      title: `Add my first ${lead}`,
      line: `Write down one possible buyer. Then you can see how a ${lead} moves along.`,
      ask: `Help me add my first ${lead}.`,
    },
    {
      id: "old-customers",
      title: "Bring in my old customers",
      line: `Add the people and the ${company} you already work with, from a file or by chat.`,
      ask: "Help me bring in my old customers.",
    },
    {
      id: "products",
      title: "Add my products",
      line: "List what you sell, so a deal can name it and its price.",
      ask: "Help me add my products.",
    },
  ];
}
