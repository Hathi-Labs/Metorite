# SHARE-3b

Tier: HIGH

Gate: AGENT-SAFE. UI gate, D145 preview first

## What

**The place of an app (task 6554, covers ORG-2, task 5697).** `package_install` gets a nullable `placement`: `sidebar` or `launcher`. A new app goes to All apps. An admin moves it. The sidebar shows the apps of the admin and the stars of the member. An install with no value keeps the place that it has today.

## Done when

The shell manifest returns the placement. An admin changes it, and a member cannot. The change writes an audit row. R8 covers the column and its check
