/**
 * "Rules an agent gets here" (task 7329): the rules that apply in one place,
 * nearest first, with the built-in rules last. Read-only.
 *
 * The server decides the list and its order (`read_place_guidance`, the walk
 * of the reader that agents use). This file only draws it.
 */
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import Badge from "@/components/ui/Badge";
import { MARKDOWN_COMPONENTS } from "@/components/markdownComponents";

import { ruleFrom, withoutTitle, type EffectiveRules } from "./guidance";

export function RulesInForce({ rules, product }: { rules: EffectiveRules; product: string }) {
  const { blocks, dropped } = rules;
  if (blocks.length === 0) {
    return <p className="text-xs text-muted-foreground">No rules apply here yet.</p>;
  }
  const own = blocks.some((b) => b.level !== "default");
  return (
    <div className="flex flex-col gap-2">
      {!own && (
        <p className="text-xs text-muted-foreground">
          Your company has not written a rule for this place yet. Agents follow the built-in rules below.
        </p>
      )}
      <ol className="flex flex-col gap-2">
        {blocks.map((b) => (
          <li key={b.id} className="rounded-lg border border-border bg-secondary/30 px-3 py-2">
            <div className="mb-1 flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-foreground">{ruleFrom(b, product)}</span>
              {b.level === "default" && <Badge>Cannot be changed</Badge>}
            </div>
            <div className="max-h-96 overflow-y-auto break-words text-xs text-foreground">
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={MARKDOWN_COMPONENTS}
                disallowedElements={["img"]}
              >
                {b.level === "default" ? withoutTitle(b.body) : b.body}
              </ReactMarkdown>
            </div>
          </li>
        ))}
      </ol>
      {own && blocks.length > 1 && (
        <p className="text-xs text-muted-foreground">
          The closest rule is first. If two rules disagree, the one higher up wins.
        </p>
      )}
      {dropped > 0 && (
        <p className="text-xs text-muted-foreground">
          These rules are too long together. Agents do not get the {dropped === 1 ? "last one" : `last ${dropped}`}.
        </p>
      )}
    </div>
  );
}

export default RulesInForce;
