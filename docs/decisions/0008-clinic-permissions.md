# D-0008: The clinic chooses who may do some actions

- **Date:** 2026-10-24
- **Status:** accepted. Superseded in part by [D-0010](0010-more-clinic-permissions.md): who writes in a visit, and where permissions are changed.

## Context
Roles are fixed: patient < nurse < doctor. Most clinics want only the doctor to call the next patient and start a visit, but in some a nurse calls patients in or starts the visit for the doctor. Opening and closing the QR form by hand (the doctor is late, or sees patients outside the usual hours) is done by the doctor in some clinics and by the desk staff in others.

## Decision
- For each of these actions, a clinic setting names the **lowest role** allowed. A higher role can always do it.

  | Action | Default |
  |---|---|
  | Call a patient | doctor |
  | Start a visit | doctor |
  | Open or close QR joining for the day | nurse |

- The setting is per role, not per person. In version 1 it is edited in the admin panel, and later in the doctor's settings screen.
- When a nurse starts a visit, the visit records who started it, and its doctor stays empty until a doctor works on it.
- Writing visit notes and finishing a visit stay doctor-only.

## Consequences
- The web app asks the backend what the current user may do, rather than deciding from the role alone.
- More actions can join the list later without a data migration, because clinic settings fall back to defaults.
- Who changed a permission, and who opened or closed joining, should go into the activity log once it exists.

## Alternatives considered
- **Per-person permissions** (for example, only the senior nurse may call patients): more flexible, but needs a screen to manage people's rights. Possible later, if a clinic asks.
- **Fixed rules for every clinic:** simpler, but some clinics work differently.
