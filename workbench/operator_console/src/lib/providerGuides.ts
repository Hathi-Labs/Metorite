import { plain } from "./plain";
// The vendors we can install a key for — the one registry, and the whole list.
//
// 🔴 **The slug is a litellm PROVIDER ID, and that is the only rule that
// matters here.** `main.py` resolves a chain step's vendor as
// `step.model.split("/", 1)[0]` and looks `provider_credential` up on exactly
// that string. So a card whose slug is not the prefix litellm uses can never
// arm anything: the key installs, the model declares, the tier binds, and the
// first request answers `503 no provider credential configured for 'gemini'`.
//
// 🔴 **Two entries were wrong that way and are fixed here.** `google` was the
// slug for Gemini and `together` for Together AI. litellm calls them `gemini`
// and `together_ai`, so both cards were dead ends that cost an operator an
// install, a model declaration, a tier binding and a 503 before telling them
// anything. `tests/unit/test_operator_console_vendor_slugs.py` now checks every
// slug in this file against `litellm.provider_list`, so the next one fails in
// CI instead of on the owner's first customer.
//
// ⚠️ **A vendor with no entry is still installable.** `check_provider` accepts
// any slug of the right shape, and the "Something else" card exists for the
// vendor we have not written up. This list is the easy path, not a gate.
//
// ⚠️ **What is deliberately NOT here.** `azure` needs an API version and a
// deployment host as well as a key, and the install form has one secret field
// and one API base — an azure card would look installable and half-work.
// `bedrock` and `vertex_ai` want a credential file rather than a key.
// `ollama` and `vllm` need no key at all, and `check_secret` refuses a
// credential shorter than 16 characters, so their cards could never be
// completed. A card that cannot be finished is worse than no card.
//
// ⚠️ URLs go stale. The eleven original entries were checked on 2026-08-29.
// The twelve URLs of the six vendors added on 2026-08-30 — xai, cohere,
// perplexity, cerebras, fireworks_ai, github — were each requested on that
// day. Ten answered 200. `console.x.ai` and Perplexity's key page answered
// 403, which is a vendor console refusing a non-browser rather than a wrong
// path. None answered 404. That is the whole of the check: it proves the path
// resolves, and it does not prove the page still says what it said.

/** What we would USE a vendor for. Matches `task_catalog.slug`, plus `vision`,
 *  which is a property of a chat model rather than a job a tier binds. */
export type VendorJob =
  | "chat"
  | "vision"
  | "transcribe"
  | "speak"
  | "image"
  | "embed"
  // CP-13b (§6A.14): typed decisions, served by a native handler.
  | "decide";

export type ProviderGuide = {
  /** The vendor's own name for itself. The slug is the litellm id, which is
   *  not always presentable — `together_ai`, `fireworks_ai`. */
  label: string;
  /** One line: what this vendor is FOR, in our system. */
  description: string;
  /** Where a person goes to create the key. */
  setupUrl: string;
  /** Where the models and their names are listed. */
  docsUrl?: string;
  steps: string[];
  /** What the key looks like, so a paste error is caught before the save. */
  keyLooksLike?: string;
  /** ⚠️ What this vendor could serve, NOT what the Router can call today.
   *  `ROUTED_TODAY` is the second fact and the page must show both. */
  serves: VendorJob[];
};

export const PROVIDER_GUIDES: Record<string, ProviderGuide> = {
  anthropic: {
    label: "Anthropic",
    description: plain("Claude models — Sonnet, Haiku and Opus, straight from the source."),
    setupUrl: "https://console.anthropic.com/settings/keys",
    docsUrl: "https://docs.anthropic.com/en/docs/about-claude/models",
    steps: [
      "Sign in at console.anthropic.com.",
      "Open API Keys, then Create Key.",
      "Copy the key and paste it here.",
    ],
    keyLooksLike: "sk-ant-…",
    serves: ["chat", "vision"],
  },
  openai: {
    label: "OpenAI",
    description: "GPT models, image generation, Whisper and text to speech.",
    setupUrl: "https://platform.openai.com/api-keys",
    docsUrl: "https://platform.openai.com/docs/models",
    steps: [
      "Sign in at platform.openai.com.",
      "Open API Keys, then Create new secret key.",
      "Check that billing is set up, or every call fails with a quota error.",
    ],
    keyLooksLike: "sk-…",
    serves: ["chat", "vision", "transcribe", "speak", "image", "embed"],
  },
  gemini: {
    label: "Google Gemini",
    description: "Gemini models. The million-token window, and a free tier to start on.",
    setupUrl: "https://aistudio.google.com/apikey",
    docsUrl: "https://ai.google.dev/gemini-api/docs/models",
    steps: [
      "Open Google AI Studio and choose Get API key.",
      "Create a key. The free tier needs no card.",
    ],
    keyLooksLike: "AIza…",
    serves: ["chat", "vision", "image", "embed"],
  },
  openrouter: {
    label: "OpenRouter",
    description:
      plain("Two hundred models behind one key — useful as a backup provider, because " +
      "it fails independently of the vendors it resells."),
    setupUrl: "https://openrouter.ai/settings/keys",
    docsUrl: "https://openrouter.ai/models",
    steps: [
      "Create an account at openrouter.ai.",
      "Open Settings, then Keys, then Create Key.",
      "Add credit if you want the paid models.",
    ],
    keyLooksLike: "sk-or-…",
    serves: ["chat", "vision"],
  },
  deepseek: {
    label: "DeepSeek",
    description: "DeepSeek V3 and R1. The cheapest capable chat here by some way.",
    setupUrl: "https://platform.deepseek.com/api-keys",
    docsUrl: "https://api-docs.deepseek.com/quick_start/pricing",
    steps: [
      "Sign in at platform.deepseek.com.",
      "Open API Keys, then Create new API key.",
      "Add balance under Billing, or the key answers 402.",
    ],
    keyLooksLike: "sk-…",
    serves: ["chat"],
  },
  groq: {
    label: "Groq",
    description: "Open models served very fast, and cheap Whisper transcription.",
    setupUrl: "https://console.groq.com/keys",
    docsUrl: "https://console.groq.com/docs/models",
    steps: [
      "Create a free account at console.groq.com.",
      "Open API Keys, then Create API Key.",
    ],
    keyLooksLike: "gsk_…",
    serves: ["chat", "transcribe"],
  },
  mistral: {
    label: "Mistral AI",
    description: "Mistral models, including Codestral. European hosting.",
    setupUrl: "https://console.mistral.ai/api-keys/",
    docsUrl: "https://docs.mistral.ai/getting-started/models/models_overview/",
    steps: ["Sign in at console.mistral.ai.", "Open API Keys, then Create new key."],
    serves: ["chat", "vision", "embed"],
  },
  xai: {
    label: "xAI Grok",
    description: "Grok models. Strong on current events, because it reads the feed.",
    setupUrl: "https://console.x.ai/",
    docsUrl: "https://docs.x.ai/docs/models",
    steps: [
      "Sign in at console.x.ai.",
      "Open API Keys, then Create API Key.",
      "Add credit under Billing before the first call.",
    ],
    keyLooksLike: "xai-…",
    serves: ["chat", "vision"],
  },
  together_ai: {
    label: "Together AI",
    description: plain("Open models at scale — Llama, Qwen, DeepSeek, at low cost."),
    setupUrl: "https://api.together.ai/settings/api-keys",
    docsUrl: "https://docs.together.ai/docs/serverless-models",
    steps: ["Create an account at api.together.ai.", "Open Settings, then API Keys."],
    serves: ["chat", "vision", "image", "embed"],
  },
  cohere: {
    label: "Cohere",
    description: "Command models, and the embeddings most worth using for search.",
    setupUrl: "https://dashboard.cohere.com/api-keys",
    docsUrl: "https://docs.cohere.com/docs/models",
    steps: [
      "Create an account at cohere.com.",
      "Open the dashboard, then API Keys.",
      "The trial key is rate limited. Create a production key to serve customers.",
    ],
    serves: ["chat", "embed"],
  },
  perplexity: {
    label: "Perplexity",
    description: "Chat that searches the web first and cites what it read.",
    setupUrl: "https://www.perplexity.ai/account/api/keys",
    docsUrl: "https://docs.perplexity.ai/getting-started/models",
    steps: [
      "Sign in at perplexity.ai.",
      "Open Settings, then API, then Generate.",
      "Buy credit first. The key does not work on a Pro subscription alone.",
    ],
    keyLooksLike: "pplx-…",
    serves: ["chat"],
  },
  cerebras: {
    label: "Cerebras",
    description: "The fastest Llama and Qwen inference available. Free tier to try.",
    setupUrl: "https://cloud.cerebras.ai/",
    docsUrl: "https://inference-docs.cerebras.ai/models/overview",
    steps: [
      "Create an account at cloud.cerebras.ai.",
      "Open API Keys, then Create Secret Key.",
    ],
    keyLooksLike: "csk-…",
    serves: ["chat"],
  },
  fireworks_ai: {
    label: "Fireworks AI",
    description: "Open models with fast cold starts. A second source for Llama and Qwen.",
    setupUrl: "https://app.fireworks.ai/settings/users/api-keys",
    docsUrl: "https://fireworks.ai/models",
    steps: [
      "Create an account at fireworks.ai.",
      "Open Settings, then API Keys, then Create API Key.",
    ],
    keyLooksLike: "fw_…",
    serves: ["chat", "vision", "image", "embed"],
  },
  github: {
    label: "GitHub Models",
    description:
      "GPT, Llama and Phi through a GitHub token. Rate limited and free, which " +
      "makes it a cheap backup rather than a primary.",
    setupUrl: "https://github.com/settings/personal-access-tokens",
    docsUrl: "https://docs.github.com/en/github-models/prototyping-with-ai-models",
    steps: [
      "Open GitHub Settings, then Developer settings, then Fine-grained tokens.",
      "Generate a token with no repository access.",
      "Under Account permissions, set Models to Read-only.",
      "Copy the token before you leave the page. GitHub shows it once.",
    ],
    keyLooksLike: "github_pat_…",
    serves: ["chat"],
  },
  assemblyai: {
    label: "AssemblyAI",
    description:
      "Speech to text that names the speakers, and handles Hindi and English " +
      "in one recording. The cheapest per hour of the transcription options. " +
      "Notes still uses its own AssemblyAI client until task 2449.",
    setupUrl: "https://www.assemblyai.com/dashboard/signup",
    docsUrl: "https://www.assemblyai.com/docs/speech-to-text/pre-recorded-audio",
    // VOX-6 (2026-11-08). litellm 1.103.0 cannot call the AssemblyAI Sync API,
    // so the Console calls it with its own handler (`stt_assemblyai.py`,
    // `native_assemblyai`). The vendor-slug fence exempts this slug from the
    // "litellm must not know it" half, because litellm lists the id.
    steps: [
      "Create an account at assemblyai.com. It includes free credit.",
      "Copy the key from the dashboard home, and install it here with the provider id assemblyai.",
      "On Models, declare assemblyai/universal-3-5-pro/hi,en for Speech to text, with the verb native_assemblyai and no streaming. The last part is the language codes, such as hi,en. Leave it off to let the vendor choose.",
      "Bind tier-stt to it on Tiers. The Console takes WAV clips only for this model.",
    ],
    serves: ["transcribe"],
  },
  deepgram: {
    label: "Deepgram",
    description: "Speech to text with speaker names. A working alternative to AssemblyAI.",
    setupUrl: "https://console.deepgram.com/signup",
    docsUrl: "https://developers.deepgram.com/docs/models-languages-overview",
    steps: [
      "Create an account at console.deepgram.com. It includes free credit.",
      "Open API Keys, then Create a New API Key.",
    ],
    serves: ["transcribe"],
  },
  // VOX-4 (2026-11-08). Scribe is ElevenLabs' speech to text. litellm calls it
  // as `elevenlabs/scribe_v2` with the verb `atranscription`, so no native
  // handler is needed. The ids come from litellm's price map (1.103.0), which
  // is also the Models feed.
  elevenlabs: {
    label: "ElevenLabs",
    description:
      "Scribe turns speech into text, and the most natural voices read text " +
      "aloud. Scribe needs no new code: litellm calls it. Voices bill per character.",
    setupUrl: "https://elevenlabs.io/app/settings/api-keys",
    docsUrl: "https://elevenlabs.io/docs/capabilities/speech-to-text",
    steps: [
      "Sign in at elevenlabs.io.",
      "Open Settings, then API Keys. Give the key access to Speech to Text.",
      "Install it here with the provider id elevenlabs.",
      "On Models, declare elevenlabs/scribe_v2 for Speech to text, with the verb atranscription and no streaming.",
      "Bind tier-stt to it on Tiers, then use Try speech to text there to prove it.",
    ],
    serves: ["speak", "transcribe"],
  },
  // 🔴 **The one vendor here that litellm cannot call** (CP-13b, D75). litellm
  // reaches TypeSafe only through its Proxy, and D58 rejects the Proxy. So the
  // Console calls it with its own handler (`handlers.py`, `native_typesafe`).
  // `test_operator_console_vendor_slugs.py` exempts this slug by name, because
  // the handler table and not litellm is what finds the key.
  typesafe: {
    label: "TypeSafe",
    description:
      plain("Jev answers typed questions about a state — yes or no, one of a list, " +
      "or a score — in well under a second. The tier-decide chain runs on it. " +
      "litellm reaches TypeSafe only through its Proxy, which we do not run, " +
      "so the Console calls it natively."),
    setupUrl: "https://typesafe.ai",
    docsUrl: "https://typesafe.ai",
    steps: [
      "Open an account at typesafe.ai and create an API key.",
      "Install it here with the provider id typesafe.",
      "On Models, declare typesafe/jev-1.13.0 for Makes decisions, with the verb native_typesafe and no streaming.",
      "Fill its profile: input USD 0.042 for each million tokens, output 0 (enter 0, not blank), window 64000.",
      "Bind tier-decide to it on Tiers, then use Try a decision there to prove it.",
    ],
    serves: ["decide"],
  },
  // CP-13h (2026-09-24). TypeSafe paused signups, so the owner reaches the
  // SAME Jev through the AI/ML API reseller. The Console calls it with the
  // same System One handler class (`native_aimlapi`). litellm knows the
  // reseller as `aiml`, not `aimlapi`, so the vendor-slug fence exempts this
  // slug, and it reads the exemption from the handler table.
  aimlapi: {
    label: "AI/ML API",
    description:
      "A reseller that serves TypeSafe's Jev, the typed decision model behind " +
      "tier-decide. Use it while TypeSafe direct signups are paused. The " +
      "Console calls it natively, and it reports its own cost for each call.",
    setupUrl: "https://aimlapi.com/app/keys",
    docsUrl: "https://docs.aimlapi.com/api-references/decision-models/typesafe/jev",
    steps: [
      "Open an account at aimlapi.com and create an API key. Make sure the key is enabled.",
      "Install it here with the provider id aimlapi.",
      "On Models, declare aimlapi/typesafe/jev for Makes decisions, with the verb native_aimlapi and no streaming.",
      // ⚠️ Review P2: a 0 here makes a call with no reported cost record a
      // FALSE zero. Empty is NULL, and NULL reads as "unknown".
      "Fill its profile: window 32000. The Console records the cost the reseller reports for each call. Leave the input and output prices EMPTY unless you know the reseller's real rate for each token. Do not enter 0, because a call with no reported cost would then record a false zero.",
      "Bind tier-decide to it on Tiers, then use Try a decision there to prove it.",
    ],
    serves: ["decide"],
  },
  // VOX-2 (2026-11-08). litellm 1.103.0 has no Sarvam transcription, so the
  // Console calls Sarvam with its own handler (`stt_sarvam.py`,
  // `native_sarvam`). The vendor-slug fence exempts this slug, and it reads
  // the exemption from the handler table. VOX-4 (task 2264) owns the full card.
  sarvam: {
    label: "Sarvam",
    description:
      "Speech to text for Indian languages and English, Hinglish included. " +
      "The Console calls Sarvam natively, and it takes WAV clips only.",
    setupUrl: "https://indus.sarvam.ai/key-management",
    docsUrl: "https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe",
    steps: [
      "Create an API key in the Sarvam dashboard.",
      "Install it here with the provider id sarvam.",
      "On Models, declare sarvam/saaras:v3/translit for Speech to text, with the verb native_sarvam and no streaming. The last part is the mode: translit, codemix, transcribe or translate.",
      "Bind tier-stt to it on Tiers.",
    ],
    serves: ["transcribe"],
  },
};

/** 📌 VOX-4 (task 2264). Which models read images, and where they bind.
 *
 *  A vision model is not a vendor, so it has no card of its own. Gemini and
 *  Anthropic already have cards (key and docs), and this note names the models
 *  and the tier. The ids are litellm's, as the Models feed lists them
 *  (litellm 1.103.0): `gemini/gemini-3.1-flash-lite` and
 *  `anthropic/claude-haiku-5-5`. Fence: `providerGuides.test.ts`. */
export const VISION_NOTE = {
  tier: "tier-vision",
  models: ["gemini/gemini-3.1-flash-lite", "anthropic/claude-haiku-5-5"],
  text:
    "Gemini 3.1 Flash-Lite and Claude Haiku 5.5 read images. Both cost well " +
    "under a tenth of a US cent for each image. Install the key of one vendor " +
    "(the Google Gemini or the Anthropic card), declare the model for Vision on " +
    "Models, and bind it on tier-vision. Then use Try image analysis on Tiers.",
};

/** Vendors we can offer a guide for. Insertion order, which is roughly the
 *  order somebody should consider them in — not alphabetical, because
 *  alphabetical puts AssemblyAI above Anthropic and says nothing. */
export const KNOWN_PROVIDERS = Object.keys(PROVIDER_GUIDES);

export function guideFor(provider: string): ProviderGuide | null {
  return PROVIDER_GUIDES[(provider || "").trim().toLowerCase()] ?? null;
}

/** The vendor's own name, or the slug back when we have never heard of it. */
export function vendorLabel(provider: string): string {
  return guideFor(provider)?.label ?? provider;
}

// ── What the Router can actually call ───────────────────────────────────────

/** 🔴 **The Router serves ONE of the six tasks.** `main.py` declares exactly
 *  one `/v1/` route — `/v1/chat/completions` — so a transcription or a voice
 *  key installs correctly, encrypts correctly, and is then called by nothing.
 *  H-46 owns the remaining endpoints and D61.1 decided their shape.
 *
 *  ⚠️ This must be shown, not hidden. An operator who installs an ElevenLabs
 *  key and hears silence will look for the fault in the key.
 *
 *  📌 `decide` joined on 2026-09-23 (CP-13b). `POST /v1/decide` serves it, so
 *  a TypeSafe key is called. Without it this page said that nothing TypeSafe
 *  does reaches a customer. */
export const ROUTED_TODAY: VendorJob[] = ["chat", "vision", "decide"];

/** Can anything this vendor does reach a customer today? */
export function isRoutedToday(provider: string): boolean {
  const g = guideFor(provider);
  // ⚠️ An unknown vendor is assumed routable. We do not know what it serves,
  // and a warning we cannot justify trains people to ignore warnings.
  if (!g) return true;
  return g.serves.some((job) => ROUTED_TODAY.includes(job));
}

// ── Sections: what a vendor is FOR ──────────────────────────────────────────
//
// ⚠️ **Derived from `serves`, never stored a second time.** A `section` field
// beside `serves` is two facts that can disagree, and the one that renders
// would quietly win.

export type SectionKey = "chat" | "decide" | "listen" | "voice" | "other";

export type Section = {
  key: SectionKey;
  title: string;
  /** One honest line about whether installing here does anything yet. */
  note: string;
};

export const SECTIONS: Section[] = [
  {
    key: "chat",
    title: "Chat and reasoning",
    note:
      "These arm the Router today. Two vendors here, bound as a tier's first " +
      "and second choice, is what turns a vendor outage into a retry.",
  },
  {
    key: "decide",
    title: "Decisions",
    note:
      "These arm tier-decide. The Router calls this vendor with its own " +
      "handler, not through litellm. Prove a binding with Try a decision on Tiers.",
  },
  {
    key: "listen",
    title: "Speech to text",
    note:
      "The Router serves speech to text on tier-stt (POST /v1/audio/transcriptions). " +
      "Bind a model to it on Tiers, then prove it with Try speech to text.",
  },
  {
    key: "voice",
    title: "Text to speech",
    note:
      plain("The Router has no speech endpoint yet. Same as above — the key " +
      "is safe here, and nothing calls it."),
  },
  {
    key: "other",
    title: "Vendors we have not written up",
    note:
      "Installed by hand, or by somebody before this page existed. The slug " +
      "must match the prefix on the model ids you declare.",
  },
];

/** Which section a vendor belongs in. Chat wins when a vendor does both —
 *  OpenAI transcribes, and nobody looks for OpenAI under Speech to text. */
export function sectionOf(provider: string): SectionKey {
  const g = guideFor(provider);
  if (!g) return "other";
  if (g.serves.includes("chat")) return "chat";
  if (g.serves.includes("decide")) return "decide";
  if (g.serves.includes("transcribe")) return "listen";
  if (g.serves.includes("speak")) return "voice";
  return "other";
}
