/**
 * Pre-paint boot script.
 *
 * Runs before React hydrates and before the first paint, so the document
 * already carries the member's density and accent when pixels first hit the
 * screen. Without it every load would flash the defaults for a frame before
 * the store caught up — the same problem next-themes solves for light/dark,
 * applied to the two axes it does not know about.
 *
 * ⚠️ The theme axis is gone (owner directive 2026-08-31). The script no
 * longer resolves or applies a `data-theme`, because there is one look and
 * `globals.css` carries it — nothing to flash between.
 *
 * Constraints: this string is executed as an inline `<script>`, so it cannot
 * import anything and must not throw. Storage keys are interpolated from
 * `storage.ts` so the script and the React store always read the same places.
 * It contains no server- or user-supplied data — the values it acts on come
 * from localStorage and are written through the CSSOM, never concatenated into
 * CSS text.
 *
 * ⚠️ **Per account** (owner bug, 2026-10-11). The script reads the pointer
 * `APPEARANCE_SCOPE_KEY` first, then each value at `<key>:<scope>`. With no
 * pointer it reads the bare keys, as before. It also copies the scope's
 * colour mode into next-themes' bare `theme` key, or removes that key when the
 * scope has none. next-themes' own script runs after this one, inside
 * `Providers`, so it reads the account's mode. `scope.ts` has the rules.
 * The copy has its own try/catch: a full storage quota must not skip the
 * density and the accent after it.
 *
 * THEME-1 (task 4966): with no pointer, the script copies the answer to the
 * sign-up question (`MODE_CHOICE_PREFIX`) into the bare `theme` key. So the
 * first screen after sign-up paints the answer, before the bind takes it.
 * The answer is keyed by email, and the script cannot know the email. So it
 * paints an answer only when the browser holds exactly one. The bind
 * corrects the mode in each other case.
 *
 * The copy sets `MODE_CHOICE_PAINTED_KEY`, so the first bind does not adopt
 * an answer of another email as a legacy mode (`adoptLegacy` in `scope.ts`).
 * A boot with a pointer deletes that key. Both parts are in the script only
 * with the design refresh flag. With the flag off, the script is the same as
 * before THEME-1 (`defaultMode.test.ts`).
 */

import { DESIGN_REFRESH } from "@/lib/designRefresh";

import { DENSITY_SCALE } from "./types";
import {
  ACCENT_FILL_PROPERTY,
  ACCENT_INK_PROPERTIES,
  ACCENT_TEXT_PROPERTIES,
  ACCENT_TEXT_SEPARATOR,
  ACCENT_PROPERTIES,
  APPEARANCE_SCOPE_KEY,
  DENSITY_PROPERTY,
  MODE_CHOICE_PAINTED_KEY,
  MODE_CHOICE_PREFIX,
  MODE_FALLBACK_KEY,
  MODE_STORAGE_KEY,
  SCOPE_SEPARATOR,
  STORAGE_KEYS,
} from "./storage";

/**
 * The script source. Generated rather than hand-written so the density scale
 * and storage keys stay in lockstep with the modules that own them.
 *
 * The look (D149): glass is the only look, and the server renders it. The
 * script holds no look code, so it cannot add or remove the attribute. It
 * only clears the `cc-look` key that the old Design switch left behind.
 * `glassLook.test.ts` fences both.
 */
export function themeBootScript(refresh: boolean = DESIGN_REFRESH): string {
  const scales = JSON.stringify(DENSITY_SCALE);
  const accentProps = JSON.stringify(ACCENT_PROPERTIES);
  const accentInkProps = JSON.stringify(ACCENT_INK_PROPERTIES);
  // No stored fill (an accent saved before UI-INK) paints the accent itself,
  // with its stored ink, until the store computes the pair.
  const mode = JSON.stringify(MODE_STORAGE_KEY);
  const sep = JSON.stringify(SCOPE_SEPARATOR);
  // A member who chose Classic stored this key. Nothing reads it now.
  const look = `try{ls.removeItem(k(${JSON.stringify(STORAGE_KEYS.look)}));}catch(e){}
`;
  // THEME-1: the two parts of the sign-up answer, with the flag only.
  const painted = JSON.stringify(MODE_CHOICE_PAINTED_KEY);
  const unmark = refresh ? `ls.removeItem(${painted});` : "";
  // THEME-1b: an account with no saved mode paints the default that its last
  // bind painted, when that was light. It is never a choice (`storage.ts`).
  const fallback = refresh
    ? `else{var f=ls.getItem(k(${JSON.stringify(MODE_FALLBACK_KEY)}));if(f==="light"){ls.setItem(${mode},f);}else ls.removeItem(${mode});}`
    : `else ls.removeItem(${mode});`;
  const choice = refresh
    ? `
else{try{var c=null,n=0;for(var i=0;i<ls.length;i++){var q=ls.key(i);if(q&&q.indexOf(${JSON.stringify(MODE_CHOICE_PREFIX)})===0){n++;c=ls.getItem(q);}}if(n===1&&(c==="light"||c==="dark")){ls.setItem(${mode},c);ls.setItem(${painted},"1");}}catch(e){}}`
    : "";

  return `(function(){try{
var d=document.documentElement,ls=window.localStorage;
var s=ls.getItem(${JSON.stringify(APPEARANCE_SCOPE_KEY)});
function k(n){return s?n+${sep}+s:n;}
${look}if(s){try{${unmark}var m=ls.getItem(k(${mode}));if(m)ls.setItem(${mode},m);${fallback}}catch(e){}}${choice}
var scale=${scales};
var den=ls.getItem(k(${JSON.stringify(STORAGE_KEYS.density)}))||ls.getItem(k(${JSON.stringify(STORAGE_KEYS.orgDensity)}));
if(scale[den])d.style.setProperty(${JSON.stringify(DENSITY_PROPERTY)},String(scale[den]));
var a=ls.getItem(k(${JSON.stringify(STORAGE_KEYS.accent)}));
if(a){var p=${accentProps};for(var i=0;i<p.length;i++)d.style.setProperty(p[i],a);
d.style.setProperty(${JSON.stringify(ACCENT_FILL_PROPERTY)},ls.getItem(k(${JSON.stringify(STORAGE_KEYS.accentFill)}))||a);
var ink=ls.getItem(k(${JSON.stringify(STORAGE_KEYS.accentInk)}));if(ink){var q=${accentInkProps};for(var j=0;j<q.length;j++)d.style.setProperty(q[j],ink);}
var tx=ls.getItem(k(${JSON.stringify(STORAGE_KEYS.accentText)}));if(tx){var z=tx.split(${JSON.stringify(ACCENT_TEXT_SEPARATOR)});if(z.length===2){d.style.setProperty(${JSON.stringify(ACCENT_TEXT_PROPERTIES.dark)},z[0]);d.style.setProperty(${JSON.stringify(ACCENT_TEXT_PROPERTIES.light)},z[1]);}}}
}catch(e){}})();`;
}
