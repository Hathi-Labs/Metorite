# ART-1

Tier: HIGH

Gate: AGENT-SAFE. Task 6544. Group ART of `ai_studio.md` §14. Dark behind `STUDIO_ART_ORGS`. The flip is the owner's, because it spends credits.

## What

Store, manifest key, the rules, routes `GET /studio/packages/{id}/assets`, `GET`, `POST`, `PUT` and `DELETE /studio/packages/{id}/assets/{name}`. Flag `STUDIO_ART_ORGS`. A generate reads the logo of the app, so the prompt names one look for the whole app.

Fence: `test_studio_assets.py`, `test_studio_assets_r8.py` (R8)

## Done when

With the flag on in a test org, the owner makes, replaces, lists and deletes a graphic, a viewer reads only the live map, a revert brings the old picture back, and with the flag off each route answers 404. The R8 tests pass on a real database.
