// What every control on the Models section is FOR — one dictionary.
//
// 🔴 **Why these live here and not inline.** The owner's complaint was that
// labels like "Can", "From" and "State" told them nothing. Two of those rows
// are gone; the rest of the page still asks a reader to know what "Reads at
// most" or "costs blind" means before they can act. A hover that explains is
// the cheapest fix, and a dictionary is what makes it reviewable: the whole
// vocabulary of a surface, readable in one file, instead of forty strings
// scattered through JSX.
//
// ⚠️ **A tooltip EXPLAINS, it never restates.** "Reads at most: the most it
// reads" is worse than nothing — it spends a hover and teaches nothing, and it
// teaches the reader that hovering is not worth doing. `help.test.ts` refuses
// an entry that merely repeats its own label.
//
// ⚠️ **Say the CONSEQUENCE where there is one.** "What the vendor charges us,
// not what a customer pays" stops the single most expensive confusion on this
// page — reading a cost as a price inverts a margin.

import type { ModelStatus } from "./modelSearch";
import { plain } from "./plain";

/** The feed strip, above everything. */
export const HELP_FEED = {
  freshness:
    plain("When we last pulled vendor facts — prices, context windows and " +
    "retirement dates — from the vendors' published price list. Nothing here " +
    "is billing truth: what a customer pays lives on Pricing."),
  fetch:
    "Pull today's vendor facts now. This updates what the vendor charges US " +
    "and changes no price a customer pays.",
  readyToAdd:
    "Jump to the models your connected vendors offer that nobody has " +
    "declared here yet. Adding one from there needs no typing.",
} as const;

/** The costs-blind banner. */
export const HELP_FILL = {
  fillAll:
    plain("Uses the vendor's own recorded price on every model that has none. " +
    "It only ADDS a price — a model you have already costed is untouched."),
} as const;

/** The toolbar and the filter row. */
export const HELP_TOOLBAR = {
  search:
    plain("Matches the model id, its name, the vendor, the description and what " +
    "it can do. Every word you type must match somewhere — try " +
    "“deepseek reads images”."),
  sort:
    "Changes the order of the cards below. “Cheapest” sorts on what " +
    "the VENDOR charges us, and a model with no recorded price sorts last " +
    "rather than first.",
  kindChip:
    plain("Show only models that can do this job. Pick several and a model must " +
    "do ALL of them — that is how you find a chat model that also reads " +
    "images."),
  attention:
    "Models that cannot serve, or cannot be costed: no vendor key " +
    "installed, no price recorded, or not declared to the Router at all.",
  clear: "Drop every filter and the search, and show the whole catalog again.",
  showMore:
    "Draw the rest of the matching models. They are held back because every " +
    "card builds a feed lookup and a price comparison, and a long catalog " +
    "makes the page slow before the first one is readable.",
} as const;

/** Tiers and their backups — where the word a customer picks meets the model
 *  we actually call. */
export const HELP_TIERS = {
  outage:
    plain("Switch a vendor off to see which tiers would stop answering. It changes " +
    "nothing — it is a question, not a switch."),
  outageChip:
    "Pretend this vendor is down. Tiers whose whole chain runs on it stop; " +
    "tiers with a step elsewhere fail over to it.",
  outageMore:
    "The vendors listed serve the most jobs. The rest each serve fewer, so " +
    "switching one off would lose less than any chip shown here.",
  section:
    "Open or close this group. The count is how many tiers are in it.",
  job:
    "The one job this tier serves. The Router refuses a model that was not " +
    "declared for it, so audio can never reach a chat model.",
  moveUp:
    "Try this model earlier. The step at position 1 serves every call; the " +
    "rest only run when the step above them fails.",
  moveDown: "Try this model later, after the step now above it.",
  remove:
    "Take this model out of the chain. Nothing is saved until you press " +
    "Save, and removing the last step leaves the tier unable to serve.",
  addBackup:
    "Add a second model to try when the first stops answering. A tier with " +
    "one model has no failover: when that model is down or rate limited, " +
    "the job stops for every customer on the tier.",
  noBackup:
    "One model only. When it is down or rate limited this job stops for " +
    "every customer on this tier, and there is nowhere for the Router to go.",
  noPrice:
    "No rate card for this tier and job, so calls through it bill nothing. " +
    "Price it on the Pricing page.",
  // 📌 Added 2026-09-22. The owner emptied a chain to rebuild it and met a
  // greyed-out Save carrying no reason at all. A disabled control with no
  // title reads as broken, not as refusing.
  saveOrder:
    "Write this order to the Router. Step 1 serves every call, and the rest " +
    "run only when the step above them fails.",
  addStep:
    "Put the chosen model at the end of the chain. Nothing reaches the " +
    "Router until you press Save this order.",
  sameProvider:
    "Every step runs on one vendor. The VENDOR is the thing that goes down, " +
    "so this is one point of failure written several times. Add a step from " +
    "a different provider.",
  notRegistered:
    "A binding names this tier but the tier list does not. It serves, and " +
    "it cannot be priced until somebody registers it.",
  rank:
    "Where this model sits in the chain. 1 serves every call; 2 runs only " +
    "when 1 fails, and so on.",
  picker:
    plain("Grouped by vendor, with the ones this chain does not use yet first — " +
    "those are the choices that give the tier a real backup. Each price is " +
    "what the VENDOR charges us, not what a customer pays."),
} as const;

/** Declaring a model by hand — the escape hatch when the feed has never heard
 *  of it. Most models should come from "available from your vendors" instead. */
export const HELP_DECLARE = {
  open:
    plain("Add a model the vendor feed does not carry. Any model the vendor's API serves " +
    "works, written up or not — but if the feed knows it, adding it above " +
    "needs no typing at all."),
  modelId:
    plain("The id the Router will call, exactly as the vendor spells it — usually " +
    "vendor/model. Getting this wrong means every call to it fails."),
  task:
    "Which job this model does. The Router refuses to route a model to a job " +
    "it was not declared for, so audio can never reach a chat model.",
  verb:
    plain("Which provider call the Router makes for it. This must match the job — " +
    "a chat model answers a completion, not a transcription."),
  streams:
    "The model can send its answer back a piece at a time. Chat and speech " +
    "do; a transcription arrives whole.",
  submit:
    "Declares the model to the Router. It records no price, so the model " +
    "arrives with no vendor price until you add one.",
} as const;

/** The three facts on every card. */
export const HELP_FACTS = {
  contextWindow:
    "The largest prompt this model accepts, counted in tokens. The vendor's " +
    "number, not ours. A dash means the vendor has not told us.",
  maxOutput:
    "The most this model will write in one reply, in tokens. A long answer " +
    "is cut off here however big the prompt was.",
  vendorPrice:
    plain("What the VENDOR charges US per million tokens. This is not what a " +
    "customer pays — that is the rate card on Pricing, keyed to the tier " +
    "they picked. Reading one as the other inverts a margin."),
  tierUse:
    "The tiers that serve from this model. A 1st choice takes every call; a " +
    "backup runs only when the choice above it fails. Changing a 1st choice " +
    "moves customer traffic immediately.",
  unused:
    plain("No tier points at this model, so nothing calls it. That is the normal " +
    "middle of setup, not a fault — bind it on Tiers & backups when ready."),
} as const;

/** The supply state chip, which is the word an operator acts on. */
export const HELP_STATUS: Record<ModelStatus, string> = {
  costed:
    plain("Declared, callable, and we know what the vendor charges — so every " +
    "call through it can be costed and its margin is real."),
  costblind:
    "Declared and callable, but no vendor price is recorded. Calls SERVE " +
    "normally; what they cost us reads as unknown, so any margin touching " +
    "this model is unknown too.",
  nokey:
    plain("We hold no live platform key for this vendor, so EVERY call to this " +
    "model fails. A price would not fix it — install the key on Providers."),
  undeclared:
    "The Router has no capability row for this model, so it will refuse to " +
    "route to it. Nothing can call it until it is declared.",
};

/** "Available from your vendors". */
export const HELP_AVAILABLE = {
  search:
    "Narrow the list within every vendor at once. Typing also opens the " +
    "vendors that matched.",
  vendor:
    "Open to see what this vendor offers that nobody has declared yet. The " +
    "count is what is on offer, not what we use.",
  colModel: "The id the Router calls, spelled exactly as the vendor spells it.",
  colJob: "What this model is for. The Router serves chat, transcribe, image and speech.",
  colContext:
    plain("The largest prompt this model accepts, counted in tokens. The vendor's " +
    "own figure — a dash means it has not published one."),
  colPrice:
    plain("What the vendor would charge US, in whatever unit it sells by — per " +
    "million tokens, per minute of audio, per character, or per image."),
  add:
    "Declares the model to the Router AND saves the vendor's facts, in one " +
    "act. No form, and nothing to type.",
  addUnpriced:
    plain("Declares the model, but the feed carries no price for it — so it will " +
    "arrive with no vendor price and its margin will read as unknown."),
  notServable:
    "The vendor price list offers this model in a mode the Router has no endpoint for " +
    "yet, so declaring it would create something nothing can call.",
  pick:
    "Tick the models you want, across as many vendors as you like, then add " +
    "them in one act. Nothing is written until you press the button.",
  pickVendor:
    "Tick every model shown for this vendor. It selects what is on screen, " +
    "so narrowing the search first is how you choose a subset.",
  addSelected:
    "Declare every model you ticked and save the vendor's facts for each. " +
    "They go one at a time, and the result says what actually landed.",
  clearPicks:
    "Untick everything, across every vendor. Nothing has been written, so " +
    "this undoes a selection and not a change.",
  showAll:
    "Draw every model this vendor offers instead of the first few. A long " +
    "list is slower to read, which is why it is not the default.",
} as const;

/** Taking a model back OUT of the catalog.
 *
 * ⚠️ **Say what survives.** An operator who cannot tell whether "remove" also
 * throws away the prices they recorded will not press it, and the catalog
 * keeps growing — which is the state this whole control exists to end.
 */
export const HELP_REMOVE = {
  open:
    "Take this model out of the catalog. It leaves this page and every " +
    "backup-chain picker on Tiers. The prices you recorded are kept, so " +
    "adding it again restores them.",
  blocked:
    "A tier still serves from this model, so removing it would break those " +
    "calls. Re-point the tier on the Tiers page first, then come back.",
  confirm:
    "Remove it now. The prices you recorded are kept, so a past cost still " +
    "reconciles and re-adding the model restores your numbers.",
  keep:
    "Leave the model exactly as it is. Nothing has been written, and the " +
    "card goes back to how you found it.",
} as const;

/** The details editor — the form that made the owner ask for all of this. */
export const HELP_DETAILS = {
  open: "Record or correct what we know about this model.",
  fillFromFeed:
    "Uses the vendor's own window, limits and prices on this model, and " +
    "saves them in one click. Nothing to type.",
  label: "A friendlier name for the lists on this page. The Router always uses the id.",
  description:
    "What this model is good at, in your words. The search box matches it, " +
    "so “cheap” or “long documents” makes it findable.",
  contextWindow: HELP_FACTS.contextWindow,
  maxOutput: HELP_FACTS.maxOutput,
  vendorIn: "What the vendor charges us per million INPUT tokens, at the peak rate.",
  vendorOut: "What the vendor charges us per million OUTPUT tokens, at the peak rate.",
  vendorCached:
    "The vendor's discounted rate for input it served from its own cache. " +
    "Without it, a cache-hitting call cannot be costed at all.",
  offpeak:
    "Only for a vendor that charges less at certain hours. Leave every box " +
    "empty and this model is priced the same all day, which is how almost " +
    "every vendor works.",
  longContext:
    "Only for a vendor that charges more above a context size. Leave empty " +
    "for one rate at every prompt length.",
  perUnit:
    plain("For a model that is not sold by the token. Fill in the one line its " +
    "job uses — a minute of audio, a character spoken, an image — and leave " +
    "the rest empty."),
  readsImages: "The model accepts images in a prompt. The Vision tier needs this.",
  thinksFirst: "The model reasons before answering, which costs more output tokens.",
  blank: plain("Leave a box empty for “we do not know”. It shows as a dash, which is true — a zero would read as a broken model."),
  copyFeed:
    "Puts the vendor's own figures in every box below. Nothing is saved " +
    "until you press Save, so you can read the numbers first.",
  save:
    plain("Write these facts to the model. Calls made after this are costed with " +
    "them — what a customer pays is unchanged, and lives on Pricing."),
  // 🔴 This used to read "anything you typed and did not save is discarded".
  // It was not true: the boxes are this component's own state and the card
  // keeps it mounted, so reopening shows exactly what you left. The wrong
  // warning is what made "Close" look like the dangerous half of a pair.
  close:
    "Shut the editor. Nothing is written until you press Save, and anything " +
    "you typed is still here when you open it again.",
} as const;

/** The Pricing board — what a customer pays, per tier.
 *
 * ⚠️ **The costliest confusion on this page is cost read as price.** Every
 * entry that names a number says whose side it is on: ours, or the customer's.
 */
export const HELP_PRICING = {
  creditValue:
    "What one credit is worth in rupees. A bank transfer converts with this " +
    "number, and every suggestion below turns vendor dollars into credits " +
    "through it. Nothing on this page can be priced until it is saved.",
  fxRate:
    "The rupee-to-dollar rate the suggestions plan with. It is a planning " +
    "figure we choose, not a live market feed, so it moves only when you " +
    "change it.",
  saveCredit:
    "Records the credit's value. It is a commercial act, so it needs " +
    "an admin, and every save is kept as history.",
  costsUs:
    "What the VENDOR charges us for this tier's first model, converted to " +
    "credits. This is our cost, never what a customer pays.",
  weCharge:
    "What a customer is billed for this tier today, in credits. The invoice " +
    "reads this exact card, so the two can never disagree.",
  plannedMargin:
    "The share of the customer's price that stays with us, going by the " +
    "price on the card and the vendor's listed cost. A forecast, not history.",
  earned:
    "The margin real traffic actually produced over the last seven days. " +
    "This is the only figure on the card that measures rather than predicts.",
  runsOn:
    plain("The model that answers first for this tier. Its vendor price is the " +
    "cost every suggestion here is built on — a backup changes our cost, " +
    "never the customer's price."),
  setPrice:
    "Open the editor for this tier. Nothing is written until you save, so " +
    "you can read the suggested figures first.",
  targetMargin:
    "The share of the price you want to keep. 60 means a job costing 400 " +
    "credits is charged 1000. Suggestions below follow it as you type.",
  useSuggestion:
    plain("Copy the suggested figures into the boxes. You can still edit them " +
    "before saving — the suggestion is a starting point, not the decision."),
  modePriced:
    "Charge a customer the figures below for every call this tier serves. " +
    "This is the only mode that puts a number on an invoice.",
  modeAbsorbed:
    "Bill nothing for this tier ON PURPOSE, because the seat price covers " +
    "it. Different from having no price, and the board draws it differently.",
  modeUnpriced:
    "Record that this tier has no price. It keeps answering customers and " +
    "keeps billing nothing, which is the state to leave deliberately.",
  inputPrice: "What a customer pays per million tokens they send.",
  outputPrice: "What a customer pays per million tokens the model writes back.",
  cachedPrice:
    "What a customer pays per million tokens the vendor served from its own " +
    "cache. Leave it equal to the input price if you do not want a discount.",
  perUnitPrice:
    plain("What a customer pays for one unit of this job — a minute of audio, an " +
    "image, a thousand characters. The unit is fixed by the job."),
  savePrice:
    "Write this card. It takes effect now, past calls keep the card they " +
    "were rated by, and repricing later is an insert, so history stays.",
  setMargin:
    "Record what you aim to keep on this tier, and the level below which " +
    "somebody should look. Both are commercial decisions, and both may be " +
    "left blank.",
  multiplier:
    "What you aim to keep, as a share of the price. It seeds the suggestion " +
    "when you price this tier, and it changes no bill by itself. Blank means " +
    "this tier offers no suggestion at all.",
  floor:
    "The realised margin below which this tier raises an alarm. Measured " +
    "against real traffic, not against the price on the card, so a tier can " +
    "sit above its floor while its intended margin is wrong. Blank means it " +
    "never alarms.",
  marginVsFloor:
    "The intended margin is what you MEANT to keep. The floor is what you " +
    "want to be told about. A tier can miss one and hold the other, which " +
    "is why they are two numbers.",
  saveMargin:
    "The margin you price TOWARDS, not the one you have earned. The card " +
    "reports what a tier actually earns, and that needs a price first. " +
    "Setting a target here lets the price editor suggest one for you.",
} as const;
