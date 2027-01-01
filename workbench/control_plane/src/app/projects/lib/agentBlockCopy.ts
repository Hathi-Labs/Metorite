/**
 * The words of the agent block of the task card, in ONE file (task 5994,
 * the spec of the card).
 *
 * The words are "agent", "machine" and "session". `agentBlock.test.ts` scans
 * this file for the words of the old model, so a word that breaks the rule
 * fails a test.
 */

export const BLOCK_COPY = {
  // Ask
  askLine: "Ask an agent to do this task…",
  askLabel: "Ask an agent",
  start: "Start",
  starting: "Starting…",
  change: "Change",
  // The name for a screen reader, because one block can also hold "Change answer".
  changeMachine: "Change machine",
  connect: "Connect a machine",
  boxLabel: "What should the agent do?",
  boxPlaceholder: "Tell the agent what to do on this task…",
  defaultBody: "Work on this task",
  pickLabel: "Machine",
  groups: { computers: "Your computers", machines: "Company machines", cloud: "Cloud" },
  // CLD-3b, the hand-off to claude.ai
  addPlace: "Add a place",
  handoffTitle: "Send it in Claude",
  handoffCopied: "The prompt is copied. Paste it in Claude, pick your repository there and press send.",
  handoffNotCopied: "The prompt was not copied. Select the text below and copy it. Then open Claude and send it there.",
  handoffShows: "The session shows on this task after it claims the task.",
  handoffPrompt: "Prompt for Claude",
  handoffCopy: "Copy",
  openClaude: "Open Claude",
  stopCloudNote: "Archive it on claude.ai too. A stop here does not close the session there.",

  startOn: (name: string) => `Start on ${name}`,
  // Task 7309: a press on such a place starts nothing, so the button does not say Start.
  sendRequest: "Send request",
  whenOpenNote: (name: string) =>
    `Nothing starts by itself here. Your request waits until you open ${name} on your computer.`,
  offlineNote: (name: string) => `${name} is off now. The agent starts when it comes back.`,
  connectSoon: "Connect a computer, so agents start by themselves",
  failed: "The agent could not start. Try again.",
  listFailed: "Could not load your machines. Try again.",

  // Task 7330. The reason and the next step of each computer are the server's words.
  notReady: (n: number) => (n === 1 ? "1 computer is not ready" : `${n} computers are not ready`),
  noneReady: "No computer can take this now",
  // The 24 hours are the limit of the server, from the request (`OFFLINE_LIMIT_MS`).
  startsIfReady: "The agent can still start there, if the computer is ready within 24 hours of your request.",
  // The card can be closed before the second machine answers.
  // An agent can hold the task already, or the answer can be lost. So the title says only what is not known.
  lookAt: (title: string) => `No new start is confirmed on "${title}"`,

  // Starting
  startingOn: (name: string) => `Starting on ${name}`,
  cancel: "Cancel",
  /** Task 7383: the same first words as the server's refusal of Cancel. */
  taken: "An agent has this task. Its first message is not here yet.",
  /** Only for a person who has Release. */
  endTaken: "To end it, open Details and press Release.",
  didNotStart: (name: string) => `${name} did not start it`,
  tryAgain: "Try again",
  waitsForOpen: (name: string) => `Not started yet. Open ${name} to start it.`,
  // A waiting request can go to the picked sign-in only (`_gate_task`).
  waitsHow: (name: string) =>
    `Open ${name} on the computer where you signed it in, and paste this prompt there. Another sign-in cannot take this request.`,
  copyPrompt: "Copy the prompt",
  // The 24 hours are the limit of the server (`OFFLINE_LIMIT_MS`).
  waitsForMachine: (name: string) =>
    `The agent starts when ${name} comes back. If that takes more than 24 hours, the agent does not start.`,
  stepLeft: (name: string, step: string) => `${name} is not ready. One step is left: ${step}.`,
  afterStep: "The agent starts after that step. If that takes more than 24 hours, it does not start.",
  /** The start is not known to wait still, so this promises less than `afterStep`. */
  canStartAfter: "The agent can start after that step, for 24 hours at most.",
  wordsFailed: "Could not read your saved answer, so nothing changed. Try again.",

  // Works
  works: (who: string) => `${who} works on it`,
  onMachine: (name: string) => `On ${name}`,
  noMachine: "The session did not name its computer",
  seeIt: (client: string, machine: string) => `To see it live, open ${client} on ${machine}.`,
  stop: "Stop",
  tell: "Tell the agent something…",
  send: "Send",
  openSession: "Open session",
  openInClaude: "Open in Claude",
  signInAs: (account: string) => `Sign in as ${account}.`,
  pickSession: (name: string) => `Then pick the session \u201c${name}\u201d.`,
  attach: "Attach in a terminal",
  copy: "Copy the command",
  copied: "Copied",
  sendMessage: "Send a message",
  message: "Message the running agent",
  messageSent: "Your last message: sent.",
  messageRead: "Your last message: the agent got it.",
  stopping: "Stopping…",
  waiting: (who: string) => `${who} waits`,

  // Asks
  asks: (who: string) => `${who} asks you`,
  // SW-121e3: nobody can answer the question, so the block asks nobody.
  asksAgain: (who: string) => `${who} must ask again`,

  // Finished
  finished: (who: string) => `${who} finished`,
  stoppedWithError: (who: string) => `${who} stopped with an error`,
  closeTask: "Looks good, close the task",
  askChange: "Ask for a change",
  changeBoxLabel: "What should change?",
  changePlaceholder: "Say what should change…",
  sendChange: "Send",
  nothingToSum: "The agent gave no summary.",
  earlier: (n: number) => (n === 1 ? "1 earlier session" : `${n} earlier sessions`),
  askAgain: "Ask again",

  // Works, Asks and the answer
  stopTitle: "Stop the agent?",
  stopBody: (who: string) => `${who} stops at its next step. After that, it cannot continue this session.`,
  stopConfirm: "Stop agent",
  yesSend: "Yes, send it",
  goBack: "Go back",
  changeAnswer: "Change answer",
  keepAnswer: "Keep my answer",
  withdrawAnswer: "Withdraw my answer",
  moreInFiles: (n: number) => `and ${n} more, in Files and Related`,

  // The fold
  details: "Details",

  // Results
  results: "Results",
  pullRequest: (n: number | null) => (n ? `Pull request ${n}` : "Pull request"),
  link: "Link",
  download: "Download",
  open: "Open",

  // The Add row
  waitOnSomeone: "Wait on someone",

  // The board
  ready: "Ready",
} as const;

/** The three starters. Each fills plain text that the member may edit. */
export const STARTERS: ReadonlyArray<{ id: string; label: string; text: string }> = [
  {
    id: "do",
    label: "Do this task",
    text: "Do this task from start to finish. Attach what you make to the task, and tell me in plain words what you did.",
  },
  {
    id: "plan",
    label: "Plan it first",
    text: "Read this task and write a plan first. Change nothing until I say yes.",
  },
  {
    id: "review",
    label: "Review it",
    text: "Review the work on this task. Tell me what is good, and what is wrong or missing.",
  },
];

