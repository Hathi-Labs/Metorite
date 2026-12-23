# BRAIN-9

Tier: HIGH

Gate: AGENT-SAFE. After C8

Task: 6542

## What

**App-to-app exports.** This row builds C12. A package names the objects and the fields that it exports. Another app reads them as the viewer

## Done when

With no export, app B reads nothing of app A. With one, B reads the exported fields only, and the row rules of A bind
