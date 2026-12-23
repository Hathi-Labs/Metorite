# SHARE-3a

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1b. UI gate, D145 preview first

## What

**"Who can use this app" (task 6554, covers ORG-3, task 5698).** One control with Everyone, Teams and People. It writes the install rows (`org`, `group:<slug>`) and the people shares that exist. It adds no second grant table. Everyone and Teams need `studio:publish` and the approval of J2b. The app page and Admin, Apps show the audience in plain words.

## Done when

A member outside the audience cannot open the app, list it in All apps, find it in search or load its chat skill. A change writes an audit row. R8 covers two orgs
