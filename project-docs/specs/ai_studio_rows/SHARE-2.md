# SHARE-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a

## What

**The reach half of C9 (task 6553).** A field takes `sensitivity`: `normal`, `personal` or `restricted` (§19.7). The stored field spec holds it. A publish may raise the level. It never lowers the level while the object holds records.

- **The right.** The owner of the app has the right to each sensitive field. A viewer has it when a grant of one of their roles names the field in `reveal`. A role with no `reveal` does not get the value. An open object gives the value of a `personal` field in the app only. A restricted field needs `access`, so an open object never holds one.
- **The reach.** Without the right, the value is absent from the app read, the search snippet and title, the chat read, the CSV export and the PDF. A filter and a sort on it are refused. With the right, a `restricted` value still goes to no model: a chat read holds `[restricted]`.
- **One place.** The store decides it beside the `hide` keys of C8a (`_View.hidden`), so no reader can skip it. The caller names its surface: `app`, `chat`, `search` or `export`.
- **Taint.** A formula, a roll-up or a lookup over a sensitive field takes its level.
- **Not here.** The encryption at rest and the audit row for each read stay in row C9.

## Done when

R8: a sensitive field stays out of each surface for a viewer without the right. A chat read never holds a restricted value, also for the owner. A filter and a sort on the field are refused, so no answer tells the value. A formula over the field hides too. A manifest with a restricted field and no `access` is refused. Lane stu-brain (task 6529) gets a comment that search may widen
