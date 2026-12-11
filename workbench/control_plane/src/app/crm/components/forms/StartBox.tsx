"use client";

/**
 * The start of a form (CRM-M10 WF-3a, task 6089): one box for a sentence, six templates and a blank form.
 *
 * The sentence goes to the chat, which makes the draft (`lib/forms/templates.ts`, `sendSentence`). A template
 * and a blank form make a draft with no model call. This file only draws, and `FormsSection` does the work.
 * It shows on the Forms tab for an org on `CRM_FORM_STUDIO_ORGS`.
 */

import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import { SENTENCE_MAX, TEMPLATES, type TemplateId } from "../../lib/forms/templates";

export const START_TITLE = "What do you want to make?";
export const START_PLACEHOLDER = "A quote form. Send the leads to me.";
export const START_HINT = "Mira makes a draft in the chat. Nobody sees it until you publish.";
export const START_FROM_TITLE = "Start a form from a template";
export const START_OR = "Or start from:";

export default function StartBox({
  onSentence,
  onTemplate,
  onBlank,
  busy = null,
  compact = false,
  sentence = true,
}: {
  /** The words of the member. The box empties after it. */
  onSentence: (words: string) => void;
  onTemplate: (id: TemplateId) => void;
  onBlank: () => void;
  /** The template that a save is making now: its button waits, and the others are off. */
  busy?: TemplateId | null;
  /** The list has forms: the box takes less room. */
  compact?: boolean;
  /** The chat exists in this shell. Off: only the templates show, because "Make it" would open nothing. */
  sentence?: boolean;
}) {
  const uid = useId();
  const [words, setWords] = useState("");
  const empty = words.trim() === "";
  const send = () => {
    if (empty) return;
    onSentence(words);
    setWords("");
  };
  return (
    <section
      className={`@container border-b border-border px-4 ${compact ? "py-3" : "py-6"}`}
      aria-labelledby={`${uid}-title`}
      data-forms-start=""
    >
      <div className="max-w-2xl space-y-3">
        {sentence ? (
          <>
            <label id={`${uid}-title`} htmlFor={`${uid}-words`} className="block text-sm font-semibold text-foreground">
              {START_TITLE}
            </label>
            <div className="flex flex-col gap-2 @md:flex-row @md:items-start">
              <Textarea
                id={`${uid}-words`}
                rows={compact ? 1 : 2}
                maxLength={SENTENCE_MAX}
                value={words}
                placeholder={START_PLACEHOLDER}
                onChange={(e) => setWords(e.target.value)}
                onKeyDown={(e) => {
                  // Enter sends, as in the chat. Shift and Enter makes a new line. A letter that an input method is
                  // still making is not a send.
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    send();
                  }
                }}
                className="w-full"
              />
              <Button variant="primary" size="md" icon="Sparkles" disabled={empty} onClick={send}>
                Make it
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              {START_HINT}
              {words.length > SENTENCE_MAX - 100 ? ` ${words.length} of ${SENTENCE_MAX} letters.` : ""}
            </p>
          </>
        ) : (
          <p id={`${uid}-title`} className="text-sm font-semibold text-foreground">{START_FROM_TITLE}</p>
        )}
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Start from a template">
          <span className="text-xs text-muted-foreground">{sentence ? START_OR : ""}</span>
          {TEMPLATES.map((t) => (
            <Button
              key={t.id}
              variant="secondary"
              size="sm"
              title={t.blurb}
              loading={busy === t.id}
              disabled={busy !== null && busy !== t.id}
              onClick={() => onTemplate(t.id)}
            >
              {t.name}
            </Button>
          ))}
          <Button variant="ghost" size="sm" disabled={busy !== null} onClick={onBlank}>
            Blank
          </Button>
        </div>
      </div>
    </section>
  );
}
