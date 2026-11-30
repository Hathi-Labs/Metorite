# K9a

Tier: HIGH

Gate: AGENT-SAFE. After C9, C8b, O5 and FO-63. Sample data only (D174.6)

## What

**The patient record package** (task 4516, `front_office_apps.md` Rung 2). The "Patient records" package of §19.11.2: the objects `history`, `intake`, `media_set`, `consult_note`, `addendum` and `outcome`. Each object has a required `patient` relation to `crm.contact` (O5) and declares `clinical: true` (FO-63). The roles `doctor` and `front_desk` hold the access of §19.11.3. A seed installs it with sample data in the Hathi Labs demo org. It adds no table and no migration

## Done when

The manifest passes the checks. Each object is `clinical`, and no hot field is restricted. Each role reads what §19.11.3 says, and a member in no mapped role reads nothing (R8). No delegated write sets a prescription. `test_studio_clinic_record_r8.py` and `test_no_delegated_write_reaches_a_prescription`
