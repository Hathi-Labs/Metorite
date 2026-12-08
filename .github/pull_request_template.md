## What changed

<One or two sentences: what this PR changes, and why.>

## The UI gate

Fill this section when the diff changes `workbench/control_plane/src`.
Otherwise, write "Visual review: no UI change" and delete the rest.
The rules are in `workbench/control_plane/DESIGN_SYSTEM.md` §11.

- [ ] The interaction, in one sentence: <who does what, and what they see next>
- [ ] The surface has its loading, empty and error states.
- [ ] A reversible action shows Undo. Only an action that you cannot undo asks first.
- [ ] The diff adds no motion token, no curve and no duration.

Visual review: <the four captures: light mode, compact density, a changed accent, 390 px. Or "no UI change".>

UX review: <a reviewer who did not build the change scored the captures against `workbench/control_plane/UX_RUBRIC.md`: the count of P0, P1, P2 and P3 findings. Or "no UI change".>

CI fails a PR that changes `workbench/control_plane/src` when no line of the body starts with "Visual review:".
With no "UX review:" line, CI warns in build. It fails when the PR carries the `harden` label.
