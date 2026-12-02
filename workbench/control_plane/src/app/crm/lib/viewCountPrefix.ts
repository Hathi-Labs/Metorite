// ── The key prefix of the CRM view counts (WS-53 CRM-UI-3) ──────────────────
//
// Each count key starts with it (`viewCounts.ts`). `call` in `api.ts` reads
// the counts again after each write. The store and `ModuleList` do so after
// each read of the list on screen. A write of a saved view changes no record,
// so it reads none: a changed view has a new key. The constant has its own
// file, so a test that mocks `api.ts` keeps it.

export const VIEW_COUNT_PREFIX = "crm:count:";
