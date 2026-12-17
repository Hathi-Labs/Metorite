"use client";

/**
 * "Where is your website made?" (CRM-M10-UX-5, text half, task 5015).
 *
 * The person picks a site builder. The card then shows the one code that builder
 * takes, the four steps, and its known limit. "Copy these steps" copies the code
 * and the steps as plain text for a web person. It only copies. It never sends mail.
 * The code comes from the server (`GET /crm/forms/{id}/embed`).
 */

import { useState } from "react";

import SelectButton from "@/components/ui/SelectButton";
import { CHOICES, codeOf, platformOf, shareText, UNKNOWN_ID, UNKNOWN_STEPS } from "../../lib/forms/platforms";
import type { FormEmbed } from "../../lib/forms/types";
import { Card } from "../SettingsCards";
import { CodeBox, CopyButton } from "./EmbedTab";

export const SHARE_QUESTION = "Where is your website made?";

export default function SharePicker({ formName, embed, initial = "", top }: { formName: string; embed: FormEmbed; initial?: string; /** The "Connected" mark of a live form (`ConnectedMark.tsx`). */ top?: React.ReactNode }) {
  const [choice, setChoice] = useState(initial);
  const platform = platformOf(choice);
  const unknown = choice === UNKNOWN_ID;
  const code = platform ? codeOf(platform, embed) : null;
  const steps = platform ? platform.steps : unknown ? UNKNOWN_STEPS : [];
  return (
    <Card title="Put it on your website" note="Pick where your website is made. You get the code and the steps for it.">
      <div className="space-y-4 p-4" data-forms-share="">
        {top}
        <div className="space-y-1">
          <label htmlFor="forms-share-platform" className="block text-xs font-medium text-foreground">
            {SHARE_QUESTION}
          </label>
          <SelectButton id="forms-share-platform" label={SHARE_QUESTION} value={choice} options={CHOICES} onChange={setChoice} prompt="Choose one" widthClass="w-full @md:w-72" />
        </div>
        {platform && code ? (
          <div className="space-y-2">
            <p className="text-xs font-semibold text-foreground">{code.title}</p>
            <CodeBox text={code.text} label={code.title} />
            <CopyButton text={code.text} label={`the ${code.title.toLowerCase()}`} />
          </div>
        ) : null}
        {unknown ? <p className="text-sm text-muted-foreground">Copy the steps below. Send them to the person who looks after your website. They get all three codes.</p> : null}
        {steps.length > 0 ? (
          <ol className="list-decimal space-y-1 pl-5 text-sm text-foreground" aria-label="Steps">
            {steps.map((s) => (
              <li key={s} className="min-w-0 break-words">
                {s}
              </li>
            ))}
          </ol>
        ) : null}
        {platform?.limit ? <p className="text-xs text-muted-foreground">Good to know: {platform.limit}</p> : null}
        {platform?.fallback ? <p className="text-xs text-muted-foreground">{platform.fallback}</p> : null}
        {steps.length > 0 ? <CopyButton text={shareText(choice, formName, embed)} label="these steps" caption="Copy these steps" /> : null}
      </div>
    </Card>
  );
}
