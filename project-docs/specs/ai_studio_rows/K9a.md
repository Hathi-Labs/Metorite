# K9a

Tier: HIGH

Gate: AGENT-SAFE. After C9, C8b, O5, FO-63 and FO-2 (the demo org). Sample data only (D174.6). The seed runs on the dev stack and in tests. A production seed and the flips of `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and `PACKAGE_HOST_ORGS` are owner acts

## What

**The patient record package** (task 4516, `front_office_apps.md` Rung 2). The "Patient records" package of §19.11.2: the objects `history`, `intake`, `media_set`, `consult_note`, `addendum` and `outcome`. Each object has a required `patient` relation to `crm.contact` (O5) and declares `clinical: true` (FO-63). The roles `doctor`, `doctor_own` and `front_desk` hold the access of §19.11.3.

The package declares no `skill`, and its `shell.search` is empty. It adds the "Who opened this record" view of §19.11.5. A seed installs it with sample data, owned by the sample doctor. It adds no table and no migration

## Done when

The manifest passes the checks. Each object is `clinical`, and no hot field is restricted. Each role reads what §19.11.3 says, and a member in no mapped role reads nothing (R8).

The third member of the demo is not the owner. No delegated write sets a prescription. Fence: `tests/unit/test_studio_clinic_record_r8.py`, with `test_no_delegated_write_reaches_a_prescription`. Start the R8 database first (`scripts/dev_db.sh`)
