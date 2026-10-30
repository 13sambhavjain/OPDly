# D-0010: More actions follow clinic permissions, and the doctor changes them in the app

- **Date:** 2026-10-27
- **Status:** accepted
- **Supersedes in part:** [D-0008](0008-clinic-permissions.md): "writing visit notes stays doctor-only", and "edited in the admin panel" for version 1.

## Context
D-0008 let each clinic choose the lowest role for three actions, and kept writing in a visit doctor-only. With the visit screen built, two needs came up:
- Some clinics want nurses to write in a visit, for example to record weight and BP.
- Typing mistakes in a patient's details, made on the QR form or at the desk, need correcting. Until now nothing could fix them.

The user decided that who writes is a permission the clinic sets, changeable by the admin or the doctor, and that doctors and nurses can both correct a patient's details.

## Decision
- Three more actions join the D-0008 list:

  | Action | Default |
  |---|---|
  | Write in a visit (its sections and visit fields) | doctor |
  | Change special conditions and family history | doctor |
  | Correct a patient's details (name, date of birth, gender, place, phone) and patient fields such as blood group | nurse |

- Finishing a visit stays doctor-only.
- A visit's doctor is still the first doctor who writes in it or finishes it. A nurse writing doesn't change that.
- A doctor can change every permission on the Settings screen. The admin panel still works too.
- The patient ID never changes when details are corrected.

## Consequences
- Doctor and nurse can now have the same visit open and both saving. That is why [D-0009](0009-visit-record-storage.md) merges the other device's changes part by part instead of stopping at the first clash.
- In a clinic with several doctors, any of them can change permissions. If that becomes a problem, changing permissions can become its own setting.
- Corrections, and changes to permissions, should go into the activity log once it exists (roadmap slice 9).

## Alternatives considered
- **Fixed rules (doctor writes, nurse reads):** simpler, but it doesn't fit clinics where nurses take vitals.
- **Permissions per person:** rejected in D-0008 for the same reason as before: it needs a screen to manage people's rights.
- **Only the admin changes permissions:** the doctor would need the person who runs the server for every change.
