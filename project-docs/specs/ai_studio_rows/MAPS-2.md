# MAPS-2

Tier: HIGH

Gate: AGENT-SAFE. The exception to CRX rule 6 (Q-MAPS-4), the route key and the flip of `MAPS_ROUTE_ORGS` are OWNER-GATE

Tasks: 6250 (slice A) and 6297 (slice B). Status (2026-12-22): built, dark behind `MAPS_ROUTE_ORGS`. The live call (done-when 11) waits for the key.

## What

A road route between two or more points, with the road distance, the drive time, the turns and the road names. The app saves the result on a record. Rung 1, with 11c, MAPS-1a and MAPS-1b.

## Done when

[STU-MAPS.md](STU-MAPS.md), the section "MAPS-2", holds the decisions, the done-when items, the fences and the verify commands. That section is the one owner of the text. This file holds the index entry only.
