/**
 * The consent texts of a saved form, as the server renders them (S4 build
 * notes, B5, task 5201). Members only: the note never shows to a visitor.
 * The editor writes no text of its own here.
 */
import { showsMarketingBox } from "../../lib/forms/previewModel";
import type { ConsentWording, FormIn } from "../../lib/forms/types";

export const NO_NOTICE_YET = "Save a privacy contact email to see the notice. The form cannot go live without it.";
export const STALE_WORDING = "You changed the privacy contact. Save the form to update these texts.";
export const BOX_OFF = "The marketing box is off. Visitors do not see it.";
export const BOX_NEEDS_EMAIL = "The marketing box shows only when the form has an Email field.";

export default function ConsentWordingView({
  wording,
  form,
  stale,
}: {
  wording: ConsentWording;
  form: Pick<FormIn, "fields" | "show_marketing_box">;
  /** True when the typed contact differs from the saved one. */
  stale: boolean;
}) {
  return (
    <section aria-label="Consent wording" className="space-y-2 rounded-lg border border-border bg-secondary p-3" data-forms-wording="">
      <h4 className="text-xs font-medium text-foreground">
        Consent wording {wording.version}
        {wording.note ? <span className="font-normal text-muted-foreground"> · {wording.note}</span> : null}
      </h4>
      {stale ? <p className="text-xs text-muted-foreground" role="status">{STALE_WORDING}</p> : null}
      <div className="space-y-0.5">
        <p className="text-[11px] text-muted-foreground">Privacy notice</p>
        <p className="break-words text-xs text-foreground">{wording.notice ?? NO_NOTICE_YET}</p>
      </div>
      <div className="space-y-0.5">
        <p className="text-[11px] text-muted-foreground">Marketing box</p>
        {showsMarketingBox(form) ? (
          <p className="break-words text-xs text-foreground">{wording.box}</p>
        ) : (
          <p className="text-xs text-muted-foreground">{form.show_marketing_box ? BOX_NEEDS_EMAIL : BOX_OFF}</p>
        )}
      </div>
    </section>
  );
}
