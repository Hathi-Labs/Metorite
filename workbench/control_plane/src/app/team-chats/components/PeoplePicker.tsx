"use client";

/**
 * Who can read a group (TC-4): the people on the list, and a search that adds
 * one. The search is the shared `SearchPicker` over the directory of the
 * share sheet (`fetchDirectory`). People only, never a group: a group shows
 * its name and its members in other places, so it would tell the company who
 * reads which chat (D-TCH-3).
 */

import { useId } from "react";

import Button from "@/components/ui/Button";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import { personDisplayName } from "@/lib/personName";
import { fetchDirectory } from "@/lib/rooms";

import { joinNames, nameOf, type Person } from "../lib/words";

/** The words under each list of people (`team_chats.md` §7.5). */
export const ONLY_THESE = "Only these people can read it, not even other admins.";

/** The words in their place when an admin takes the last person off a group. */
const NOBODY = "Nobody can read this group until you add a person.";

function alsoReads(already: readonly Person[]): string {
  return `${joinNames(already.map(nameOf))} can read it too, because they read this group before. Nobody else can, not even other admins.`;
}

/** Keep Enter from the form around a field. */
export function keepEnter(e: { key: string; preventDefault: () => void }): void {
  if (e.key === "Enter") e.preventDefault();
}

export default function PeoplePicker({
  people,
  onChange,
  me,
  error,
  disabled,
  titled = false,
  already = [],
}: {
  people: readonly Person[];
  onChange: (next: Person[]) => void;
  /** The email of the person who picks. */
  me: string;
  error?: string | null;
  disabled?: boolean;
  /** The title of the dialog asks already, so the label is for a screen reader. */
  titled?: boolean;
  /** The people who read the group before, and still can. They have no chip. */
  already?: readonly Person[];
}) {
  const id = useId();
  const errorId = `${id}-error`;

  async function search(query: string): Promise<SearchHit[]> {
    const found = await fetchDirectory(query);
    return found
      .filter((d) => d.kind === "person" && !people.some((p) => p.email === d.subject))
      .map((d) => ({
        id: d.subject,
        name: personDisplayName(d.displayName, d.subject),
        hint: d.subject,
      }));
  }

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className={titled ? "sr-only" : "text-xs font-medium text-foreground"}>
        Who can read it
      </label>
      {people.length > 0 ? (
        <ul aria-label="Who can read it" className="flex max-h-52 flex-wrap gap-1.5 overflow-y-auto">
          {people.map((p) => {
            const name = nameOf(p);
            return (
              <li
                key={p.email}
                title={p.email}
                className="flex max-w-full items-center gap-0.5 rounded-full bg-secondary pl-3 text-xs text-foreground"
              >
                <span className="min-w-0 truncate">{p.email === me ? `${name} (you)` : name}</span>
                {/* `type`: a button of a form with none is its submit button, so Enter would press it. */}
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-xs"
                  icon="X"
                  aria-label={`Take ${name} off the list`}
                  disabled={disabled}
                  onClick={() => onChange(people.filter((q) => q.email !== p.email))}
                />
              </li>
            );
          })}
        </ul>
      ) : null}
      {/* Enter in the search picks a person, and it never sends the form around it. */}
      <div onKeyDown={keepEnter}>
        <SearchPicker
          id={id}
          label="People"
          placeholder="Add a person"
          icon="User"
          search={search}
          searchKey={people.map((p) => p.email).join(" ")}
          searchEmpty
          openOnFocus={false}
          value={null}
          onChange={(hit) => {
            if (hit) onChange([...people, { email: hit.id, name: hit.name }]);
          }}
          errorText={() => "We could not load the people of your company. Try again."}
          invalid={Boolean(error)}
          refused={Boolean(error)}
          describedBy={error ? errorId : undefined}
          disabled={disabled}
        />
      </div>
      {error ? (
        <p id={errorId} role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <p className="text-xs text-muted-foreground">
        {already.length > 0 ? alsoReads(already) : titled && people.length === 0 ? NOBODY : ONLY_THESE}
      </p>
    </div>
  );
}
