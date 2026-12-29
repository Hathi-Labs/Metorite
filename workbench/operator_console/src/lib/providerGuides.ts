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
// any slug of the right shape, and the "Other" choice exists for the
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
  /** Where a person goes to create the key. */
  setupUrl: string;
  /** Where the models and their names are listed. */
  docsUrl?: string;
  steps: string[];
  /** What the key looks like, so a paste error is caught before the save. */
  keyLooksLike?: string;
  /** What this vendor can do. The key dialog shows it. */
  serves: VendorJob[];
};

export const PROVIDER_GUIDES: Record<string, ProviderGuide> = {
  anthropic: {
    label: "Anthropic",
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
    setupUrl: "https://console.mistral.ai/api-keys/",
    docsUrl: "https://docs.mistral.ai/getting-started/models/models_overview/",
    steps: ["Sign in at console.mistral.ai.", "Open API Keys, then Create new key."],
    serves: ["chat", "vision", "embed"],
  },
  xai: {
    label: "xAI Grok",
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
    setupUrl: "https://api.together.ai/settings/api-keys",
    docsUrl: "https://docs.together.ai/docs/serverless-models",
    steps: ["Create an account at api.together.ai.", "Open Settings, then API Keys."],
    serves: ["chat", "vision", "image", "embed"],
  },
  cohere: {
    label: "Cohere",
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
    setupUrl: "https://www.assemblyai.com/dashboard/signup",
    docsUrl: "https://www.assemblyai.com/docs/speech-to-text/pre-recorded-audio",
    // VOX-6 (2026-11-08). litellm 1.103.0 cannot call the AssemblyAI Sync API,
    // so the Console calls it with its own handler (`stt_assemblyai.py`,
    // `native_assemblyai`). The vendor-slug fence exempts this slug from the
    // "litellm must not know it" half, because litellm lists the id.
    steps: [
      "Create an account at assemblyai.com. It includes free credit.",
      "Copy the key from the dashboard home.",
      "Then add the model assemblyai/universal-3-5-pro/hi,en by id. The last part is the languages. With none, the vendor chooses.",
      "Put it in the Speech to text tier, and use Test. It takes WAV clips only.",
    ],
    serves: ["transcribe"],
  },
  deepgram: {
    label: "Deepgram",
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
    setupUrl: "https://elevenlabs.io/app/settings/api-keys",
    docsUrl: "https://elevenlabs.io/docs/capabilities/speech-to-text",
    steps: [
      "Sign in at elevenlabs.io.",
      "Open Settings, then API Keys. Give the key access to Speech to Text.",
      "Then add the model elevenlabs/scribe_v2.",
      "Put it in the Speech to text tier, and use Test.",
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
    setupUrl: "https://typesafe.ai",
    docsUrl: "https://typesafe.ai",
    steps: [
      "Open an account at typesafe.ai and create an API key.",
      "Then add the model typesafe/jev-1.13.0 by id.",
      "Edit it: $0.042 in, 0 out and not blank. It reads 64000 tokens.",
      "Put it in the Decisions tier, and use Test.",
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
    setupUrl: "https://aimlapi.com/app/keys",
    docsUrl: "https://docs.aimlapi.com/api-references/decision-models/typesafe/jev",
    // ⚠️ Review P2: a 0 makes a call with no stated cost record a FALSE zero.
    // Empty is NULL, and NULL reads as "not known".
    steps: [
      "Open an account at aimlapi.com and create an API key. Make sure the key is enabled.",
      "Then add the model aimlapi/typesafe/jev by id. It reads 32000 tokens.",
      "Leave its price empty, because the vendor states the cost of each call. A 0 would record a false zero.",
      "Put it in the Decisions tier, and use Test.",
    ],
    serves: ["decide"],
  },
  // VOX-2 (2026-11-08). litellm 1.103.0 has no Sarvam transcription, so the
  // Console calls Sarvam with its own handler (`stt_sarvam.py`,
  // `native_sarvam`). The vendor-slug fence exempts this slug, and it reads
  // the exemption from the handler table. VOX-4 (task 2264) owns the full card.
  sarvam: {
    label: "Sarvam",
    setupUrl: "https://indus.sarvam.ai/key-management",
    docsUrl: "https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe",
    steps: [
      "Create an API key in the Sarvam dashboard.",
      "Then add the model sarvam/saaras:v3/translit by id. The last part is translit, codemix, transcribe or translate.",
      "Put it in the Speech to text tier, and use Test.",
    ],
    serves: ["transcribe"],
  },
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
