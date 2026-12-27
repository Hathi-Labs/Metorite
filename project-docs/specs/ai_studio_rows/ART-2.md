# ART-2

Tier: STD

Gate: AGENT-SAFE. Task 6545. Group ART of `ai_studio.md` §14. Dark behind `STUDIO_ART_ORGS`. The flip is the owner's, because it spends credits.

## What

The kit part `<AppImage door={door} name="...">` and the door method `asset(name)`. The preview and the live screen read bytes through the parent, as `FileView` does. A missing name draws the fallback that the screen gives, or nothing.

The shell fact `studio_art` gates `cc.door.asset` in the SDK of a code-first screen, so the script of a frame does not change while the flag is off.

Fence: `appAsset.test.tsx`, `test_auth_me_shell.py`

## Done when

A screen with `<AppImage door={door} name="x">` shows the picture in the preview and in the live app, and shows its fallback when the name is missing.
