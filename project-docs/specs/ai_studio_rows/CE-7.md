# CE-7

Tier: STD

Gate: AGENT-SAFE. After CE-3 and L1 (task 4785). Task 4797. Joins L2

## What

**A whole code app** (§6.6.2). A package with `format = code` holds screens (L1) and modules (CE-3). It publishes through the one route, with the review of CE-8. An old App Workshop app moves into such a package (L2)

## Done when

An existing App Workshop app opens and runs from Studio. A change by Mira makes a new version after review. Its data moves only through the door. Fence: `tests/unit/test_studio_code_app_r8.py` holds that a code package reads and writes only through the door, as the viewer
