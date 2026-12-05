"use client";

/**
 * One named value as its chip, by its kind (`lib/cardFields.ts`).
 *
 * A tag is the tag pill, a status is the shared status chip, a person is a
 * person pill, and a date is a formatted date. `CardFieldValue.tsx` draws a
 * card value through this, and the Table and the Board draw their cells
 * through it. So a name draws the same way on each surface.
 *
 * It takes a name that is already known. It reads no mark and looks up no
 * task. The plain text of a card, and a task named by `#n`, stay in
 * `ValueElement` (`CardFieldValue.tsx`).
 *
 * ⚠️ This file imports no chat module (no `FencedText`, no `ChatTaskRef`).
 * The kit of a custom screen holds it, and its frame has no network and no
 * router (task 4883). Fence: `lib/studio/studioKitClosure.test.ts`.
 */

import EntityPill from "@/components/ui/EntityPill";
import {
  type FieldKind,
  type ValueItem,
  formatCardDate,
  formatMinutes,
  formatPlain,
  formatWords,
  personOf,
} from "@/lib/cardFields";
import { accentForHue, resolveHue, statusAccent } from "@/lib/statusAccent";
import { categoryLabel } from "@/lib/statusCategory";

export default function ValueChip({ item, kind }: { item: ValueItem; kind: FieldKind }) {
  const text = item.text;
  switch (kind) {
    case "task":
      return <EntityPill fit kind="task" label={text} number={item.number} />;
    case "tag":
      return <EntityPill fit kind="tag" label={text} />;
    case "status":
      // A phrase in the place of a name ("the default") is words, not a lane.
      if (/^the\s/i.test(text)) return <span className="text-foreground">{text}</span>;
      return <EntityPill fit kind="status" label={text} accent={statusAccent({ name: text })} />;
    case "category":
      return (
        <EntityPill fit kind="status" label={categoryLabel(text)} accent={statusAccent({ category: text, name: text })} />
      );
    case "color": {
      // PJP-1: a swatch in the hue, and the hue's name. A hex code maps by
      // the same rule as the server (`resolveHue`).
      const hue = resolveHue({ color: text });
      return (
        <span className="inline-flex items-center gap-1.5 text-foreground">
          <span aria-hidden className={`inline-block size-2.5 shrink-0 rounded-full ${accentForHue(hue).dot}`} />
          {formatWords(hue)}
        </span>
      );
    }
    case "person": {
      if (text.startsWith("agent:")) return <EntityPill fit kind="agent" label={text.slice(6)} />;
      // "Priya (priya@x.io)" is a name and an address, never one label.
      const who = personOf(text);
      return <EntityPill fit kind="person" label={who.name} email={who.email} />;
    }
    case "project":
      return <EntityPill fit kind="project" label={text} />;
    // A value in the value column is already set apart by its label, so it
    // draws in the body weight. Only a name inside running text is emphasised.
    case "date":
      return <span className="text-foreground">{formatCardDate(text)}</span>;
    case "minutes":
      return <span className="text-foreground">{formatMinutes(text)}</span>;
    case "flag":
      return <span className="text-foreground">{formatPlain(text)}</span>;
    case "words":
      return <span className="text-foreground">{formatWords(text)}</span>;
    default:
      return (
        <span className="text-foreground">
          {item.number && <span className="text-muted-foreground">{item.number} </span>}
          {text}
        </span>
      );
  }
}
