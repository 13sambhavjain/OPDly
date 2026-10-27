# D-0009: How the visit record is stored and saved

- **Date:** 2026-10-25
- **Status:** proposed

## Context
The visit screen needs the clinic-defined fields and lists from [D-0001](0001-clinic-configurable-core.md), a patient history that outlives any one visit, and a screen the doctor types into all day. These choices are hard to change once real records exist.

## Decision
- **Where definitions live.** Field definitions and short lists that only shape the screen (special conditions, symptoms, family history conditions) live in the clinic settings, with OPDly's defaults in code. Catalogues that other records point at, or that carry prices or codes (drugs, tests, procedures), will be tables.
- **Field values** are stored by the field's key next to the record they describe: on the patient (for example blood group) or on the visit (for example weight). A key never changes. A field the clinic removes stops showing, but values already stored are kept.
- **Patient history.** Special conditions and family history are rows on the patient, not on a visit.
  - A condition copies its name from the list when it is recorded, so it keeps its meaning if the list changes later.
  - Entries are never deleted. A condition that is over is marked ended, and an entry made by mistake is marked removed.
- **Saving a visit.**
  - Everything written in a visit is saved as one document.
  - Each row carries an ID made by the web app, so a row keeps its identity from one save to the next. Nurse tasks and bills will point at these rows.
  - Each save says which version it started from. A save from an older version is refused, and the screen asks to reload.
  - The web app saves one second after the doctor stops typing, and again before finishing or leaving the visit.

## Consequences
- Until the settings screens exist (roadmap slice 10), lists and fields are edited as JSON in the admin panel.
- Changing a field's unit changes the meaning of values already stored. A new unit needs a new field.
- After a conflict, one device reloads and loses what it hadn't saved. With one doctor this should be rare, and edits are not merged.
- Removed entries still hold patient data, so a request to erase a patient's data must cover them ([pre-release checklist](../roadmap.md#pre-release-checklist)).

## Alternatives considered
- **Field definitions and lists as tables:** easier to edit one row at a time in the admin panel. But the defaults would have to be copied into every new clinic, and each list would need its own endpoints.
- **One request per row:** finer-grained, but many more endpoints, and a half-saved visit is harder to reason about.
- **A Save button instead of saving automatically:** simpler, but notes are lost when the doctor forgets to press it.
- **The last save wins:** simplest, but it silently loses notes when the visit is open on two devices.
