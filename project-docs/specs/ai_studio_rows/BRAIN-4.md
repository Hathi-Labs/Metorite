# BRAIN-4

Tier: HIGH

Gate: AGENT-SAFE. One PR for each act

Task: 6536

## What

**Chat parity for the last acts.** The acts are draft revisions (list, revert), run-as consent, the code right, share, uninstall, pin and CSV import. For the code right, task 5031 holds answer (b): the chat does all four, each on a card. The phrasings that the `studio-views` words miss (task 4393) are fixed here. A new tool goes in a dark pack and never in `studio` or `studio-more`, because of the tool cap. A CSV import takes a file that the member attached in the chat, and the model never types the rows

## Done when

Each act has a row in `COVERED` of `chat_parity.py`, and `DEBT_CEILING` of studio goes down. Each write that changes a right, a share or an install shows one card
