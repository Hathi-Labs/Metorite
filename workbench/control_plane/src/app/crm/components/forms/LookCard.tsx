"use client";

/**
 * The look of a form (CRM-FORMS WF-1a and UX-6, tasks 5891 and 5016): the words
 * that a visitor reads, five looks, the corners, the columns, a main colour,
 * the logo and a see-through background. The server checks each value and draws
 * the page (`routes/crm/form_design.py`). The preview beside it is that page.
 * With `kit` it also has the picture look and the layouts (WF-3e, task 6094).
 *
 * A swatch is a picture of the public page. That page has the same colours in
 * each theme of the app, so a swatch is black on white and takes no token.
 */

import { useId } from "react";

import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Switch from "@/components/ui/Switch";
import {
  BUTTON_MAX,
  COLOR_PATTERN,
  CORNERS,
  hasBackground,
  hasCorners,
  HEADLINE_MAX,
  hasLayouts,
  INTRO_MAX,
  type LayoutId,
  layoutOf,
  layoutPatch,
  LAYOUTS,
  LOOKS,
  looksFor,
  lookOf,
  PICTURE_ALT_MAX,
} from "../../lib/forms/design";
import { SUBMIT_WORD } from "../../lib/forms/previewModel";
import type { FormDesign, FormLook } from "../../lib/forms/types";
import { Card } from "../SettingsCards";
import { PictureDrop } from "./PictureFields";

/** The colour picker of a browser must have a value. Black stands for "none". */
const NO_COLOR = "#000000";

export const LOOK_NOTE = "What your visitors see. The preview shows each change.";
export const NO_HEADLINE = "With no headline, visitors read the form name.";
export const NO_LOGO = "There is no logo to show yet. An admin adds it in Settings, Organisation, Branding.";

export const PICK_PICTURE = "Choose a picture. With none, visitors see the form alone.";
export const PICTURE_ON_PAGE = "The preview shows your picture.";
export const PICTURE_OF_LANDING = "This form has a landing page with its own pictures. This one shows in a frame on your website.";
export const ALT_LABEL = "What it shows, for people who cannot see it (optional)";

/** The shapes of one swatch: the page, the headline, a field and the button. */
const SWATCHES: Record<FormLook, { page: string; title: string; field: string; button: string }> = {
  clean: {
    page: "bg-white",
    title: "h-1.5 w-9 rounded-full bg-black/80",
    field: "h-2.5 rounded-[2px] border border-black/40",
    button: "h-2.5 w-6 rounded-[2px] bg-black/85",
  },
  soft: {
    page: "bg-white bg-linear-to-b from-black/10 to-black/10",
    title: "h-1.5 w-9 rounded-full bg-black/70",
    field: "h-2.5 rounded-full border border-black/15 bg-white",
    button: "h-2.5 w-full rounded-full bg-black/85",
  },
  bold: {
    page: "bg-white",
    title: "h-3 w-10 bg-black",
    field: "h-2.5 border-2 border-black",
    button: "h-3 w-7 border-2 border-black bg-black",
  },
  quiet: {
    page: "bg-white",
    title: "h-1 w-10 bg-black/60",
    field: "h-2.5 border-b border-black/60",
    button: "h-1.5 w-6 border-b-2 border-current text-black",
  },
  night: {
    page: "bg-black",
    title: "h-1.5 w-9 rounded-full bg-white/90",
    field: "h-2.5 rounded-[2px] border border-white/40 bg-white/15",
    button: "h-2.5 w-6 rounded-[2px] bg-white/90",
  },
  picture: {
    page: "bg-white bg-origin-border bg-linear-to-r from-black/60 from-35% to-white to-35% pl-[42%]",
    title: "h-1.5 w-6 rounded-full bg-black/80",
    field: "h-2.5 rounded-[2px] border border-black/40",
    button: "h-2.5 w-5 rounded-[2px] bg-black/85",
  },
};

function Swatch({ look, color }: { look: FormLook; color: string | null }) {
  const s = SWATCHES[look];
  // The text button of Quiet has no fill, so its line takes the colour.
  const paint = !color ? undefined : look === "quiet" ? { color } : { backgroundColor: color };
  return (
    <span aria-hidden="true" className={`flex h-20 w-full flex-col gap-1.5 rounded-md border border-border p-2 ${s.page}`}>
      <span className={s.title} />
      <span className={`w-full ${s.field}`} />
      <span className={`w-full ${s.field}`} />
      <span className={s.button} style={paint} />
    </span>
  );
}

export default function LookCard({
  design,
  formName,
  onChange,
  noLogo = false,
  kit = false,
  landing = false,
  onPicture,
  onSay,
  pageLink,
  only,
  children,
}: {
  design: FormDesign;
  /** The headline of a form that has none. */
  formName: string;
  onChange: (patch: Partial<FormDesign>) => void;
  /** The company has no logo yet. */
  noLogo?: boolean;
  /** `form_kit` of `GET /crm/mode`: the picture look and the layouts (WF-3e). */
  kit?: boolean;
  /** The form is a landing page, which has its own pictures. */
  landing?: boolean;
  /** A picture arrived. `was` is the picture of the form when its upload began. */
  onPicture?: (id: string, was: string) => void;
  /** Words for the member when this card is gone before the picture came. */
  onSay?: (words: string) => void;
  /** A part that the member picked on the page: its words, or the rest (WF-3b). Absent: the whole card. */
  only?: "words" | "look";
  /** The issues of this card. */
  /** A link to the public page, for a live form. */
  pageLink?: React.ReactNode;
  children?: React.ReactNode;
}) {
  const uid = useId();
  const look = lookOf(design);
  const looks = looksFor(design, kit);
  const layout = layoutOf(design);
  const typed = design.color?.trim() ?? "";
  const color = COLOR_PATTERN.test(typed) ? typed : null;
  const label = "block text-xs font-medium text-foreground";
  return (
    <Card title={only === "words" ? "Words" : "Look"} note={LOOK_NOTE}>
      <div className="space-y-4 p-4" data-forms-look="">
        {only === "look" ? null : (<>
        <div className="space-y-1">
          <label htmlFor={`${uid}-headline`} className={label}>Headline</label>
          <Input
            id={`${uid}-headline`}
            data-pick-focus={only ? "headline" : undefined}
            value={design.headline ?? ""}
            maxLength={HEADLINE_MAX}
            placeholder={formName.trim() || "Get a quote"}
            aria-describedby={`${uid}-headline-hint`}
            onChange={(e) => onChange({ headline: e.target.value })}
          />
          <p id={`${uid}-headline-hint`} className="text-xs text-muted-foreground">{NO_HEADLINE}</p>
        </div>
        <div className="grid gap-3 @md:grid-cols-[minmax(0,1fr)_10rem]">
          <div className="space-y-1">
            <label htmlFor={`${uid}-intro`} className={label}>Line under it (optional)</label>
            <Input
              id={`${uid}-intro`}
            data-pick-focus={only ? "intro" : undefined}
              value={design.intro ?? ""}
              maxLength={INTRO_MAX}
              placeholder="We answer in one working day."
              onChange={(e) => onChange({ intro: e.target.value })}
            />
          </div>
          <div className="space-y-1">
            <label htmlFor={`${uid}-button`} className={label}>Button words</label>
            <Input
              id={`${uid}-button`}
            data-pick-focus={only ? "button" : undefined}
              value={design.button ?? ""}
              maxLength={BUTTON_MAX}
              placeholder={SUBMIT_WORD}
              onChange={(e) => onChange({ button: e.target.value })}
            />
          </div>
        </div>
        </>)}

        {only === "words" ? null : (<>
        <div className="space-y-1.5">
          <span id={`${uid}-look`} className={label}>Pick a look</span>
          <div role="radiogroup" aria-labelledby={`${uid}-look`} className={`grid grid-cols-2 gap-2 ${looks.length > 5 ? "@sm:grid-cols-3" : "@lg:grid-cols-5"}`}>
            {looks.map((l) => (
              <Button
                key={l.id}
                variant="secondary"
                size="none"
                role="radio"
                aria-checked={look === l.id}
                selected={look === l.id}
                title={l.note}
                layout="flex flex-col items-stretch"
                className="gap-1.5 rounded-lg p-1.5 text-xs"
                radius="keep"
                onClick={() => onChange({ look: l.id })}
              >
                <Swatch look={l.id} color={color} />
                <span>{l.label}</span>
              </Button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{LOOKS.find((l) => l.id === look)?.note}.</p>
        </div>

        {look === "picture" ? (
          <div className="space-y-3" data-look-picture="">
            <PictureDrop
              id={design.picture ?? ""}
              on={() => PICTURE_ON_PAGE}
              onMade={(made, was) => onPicture?.(made.id, was)}
              onSay={(words) => onSay?.(words)}
            />
            {design.picture ? (
              <>
                <div className="space-y-1">
                  <label htmlFor={`${uid}-alt`} className={label}>{ALT_LABEL}</label>
                  <Input
                    id={`${uid}-alt`}
                    value={design.picture_alt ?? ""}
                    maxLength={PICTURE_ALT_MAX}
                    placeholder="The new printer in a workshop"
                    onChange={(e) => onChange({ picture_alt: e.target.value })}
                  />
                </div>
                <Button variant="ghost" size="sm" icon="X" onClick={() => onChange({ picture: null, picture_alt: null })}>
                  Remove the picture
                </Button>
              </>
            ) : (
              <p className="text-xs text-muted-foreground">{PICK_PICTURE}</p>
            )}
            {landing ? <p className="text-xs text-muted-foreground">{PICTURE_OF_LANDING}</p> : null}
          </div>
        ) : null}

        <div className="space-y-1.5">
          <label htmlFor={`${uid}-color`} className={label}>Main colour</label>
          <div className="flex flex-wrap items-center gap-2">
            <Input
              type="color"
              aria-label="Pick the main colour"
              value={color ?? NO_COLOR}
              className="h-9 w-12 cursor-pointer p-1"
              onChange={(e) => onChange({ color: e.target.value })}
            />
            <Input
              id={`${uid}-color`}
              value={design.color ?? ""}
              maxLength={7}
              placeholder="Automatic"
              spellCheck={false}
              aria-describedby={`${uid}-color-hint`}
              className="w-32 font-mono"
              onChange={(e) => onChange({ color: e.target.value })}
            />
            {typed ? (
              <Button variant="ghost" size="sm" onClick={() => onChange({ color: null })}>
                Use automatic
              </Button>
            ) : null}
          </div>
          <p id={`${uid}-color-hint`} className="text-xs text-muted-foreground">
            It colours the button. We pick black or white words for it, so people can always read them.
          </p>
        </div>

        {hasCorners(design) ? (
          <div className="space-y-1.5">
            <span className={label}>Corners</span>
            <Tabs
              tabs={CORNERS}
              activeTab={design.corners ?? "auto"}
              onTabChange={(id) => onChange({ corners: id === "auto" ? null : (id as FormDesign["corners"]) })}
              variant="segmented"
              chrome="inline"
            />
          </div>
        ) : null}

        {hasLayouts(design, kit) ? (
          <div className="space-y-1.5">
            <span id={`${uid}-layout`} className={label}>Layout</span>
            <div role="radiogroup" aria-labelledby={`${uid}-layout`} className="grid grid-cols-2 gap-2">
              {LAYOUTS.map((l) => (
                <Button
                  key={l.id}
                  variant="secondary"
                  size="sm"
                  role="radio"
                  aria-checked={layout === l.id}
                  selected={layout === l.id}
                  onClick={() => onChange(layoutPatch(l.id as LayoutId))}
                >
                  {l.label}
                </Button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{LAYOUTS.find((l) => l.id === layout)?.note}.</p>
            {pageLink}
          </div>
        ) : (
        <div className="space-y-1.5">
          <span className={label}>Columns</span>
          <Tabs
            tabs={[
              { id: "1", label: "One" },
              { id: "2", label: "Two" },
            ]}
            activeTab={design.columns === 2 ? "2" : "1"}
            onTabChange={(id) => onChange({ columns: id === "2" ? 2 : null })}
            variant="segmented"
            chrome="inline"
          />
          <p className="text-xs text-muted-foreground">A phone always shows one.</p>
        </div>
        )}

        <div className="space-y-1">
          <div className="flex items-center justify-between gap-3">
            <span className="text-sm text-foreground">Show your logo</span>
            <Switch checked={!!design.logo} onChange={(logo) => onChange({ logo })} label="Show your logo" />
          </div>
          <p className="text-xs text-muted-foreground" role={design.logo && noLogo ? "status" : undefined}>
            {design.logo && noLogo ? NO_LOGO : "It is the logo of your company settings."}
          </p>
        </div>

        {hasBackground(design) ? (
          <div className="space-y-1">
            <div className="flex items-center justify-between gap-3">
              <span className="text-sm text-foreground">See-through background</span>
              <Switch
                checked={design.background === "clear"}
                onChange={(on) => onChange({ background: on ? "clear" : null })}
                label="See-through background"
              />
            </div>
            <p className="text-xs text-muted-foreground">Your website shows behind the form. It is for a light website.</p>
          </div>
        ) : null}
        </>)}
        {children}
      </div>
    </Card>
  );
}
