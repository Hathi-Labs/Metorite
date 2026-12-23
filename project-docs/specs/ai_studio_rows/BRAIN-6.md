# BRAIN-6

Tier: HIGH

Gate: AGENT-SAFE. After C9

Task: 6539

## What

**Search, part 1.** An app with a text field joins the `studio` search source with no `shell.search` in its manifest, for an org on a new flag. An explicit empty list says no. It extends the one source (`retrieval/sources.py`, C5a). **It waits for C9** (lane stu-share, task 6530), because a default that shows each text field must know which field is sensitive

## Done when

An app with no `shell.search` gives a hit. A field with a sensitivity gives no hit and no snippet. An empty list gives no hit
