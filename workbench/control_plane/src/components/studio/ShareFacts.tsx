/** The facts and the notes of one card of the window "Who can use this app", for a person and for a team (WS-STU SHARE-3a-2). */
import Icon from "@/components/Icon";
import type { Fact } from "@/lib/studio/appShareModel";

export default function ShareFacts({ facts, notes }: { facts: readonly Fact[]; notes: readonly string[] }) {
  return (
    <>
      <ul aria-label="What this changes" className="flex flex-col gap-2">
        {/* A fact can be a gain or a loss, so its mark is neutral. A check mark beside "cannot" reads as a yes. */}
        {facts.map(({ words, warn }) => (
          <li key={words} className="flex items-start gap-2 text-sm text-foreground">
            <Icon name={warn ? "TriangleAlert" : "ChevronRight"} className={`mt-0.5 h-4 w-4 shrink-0 ${warn ? "text-warning" : "text-muted-foreground"}`} aria-hidden />
            <span className="min-w-0 break-words">{words}</span>
          </li>
        ))}
      </ul>
      {notes.map((words) => <p key={words} className="break-words text-xs text-muted-foreground">{words}</p>)}
    </>
  );
}
