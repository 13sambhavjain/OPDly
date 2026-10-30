# D-0009: How the visit record is stored and saved

- **Date:** 2026-10-25, revised 2026-10-27 (merging changes from another device)
- **Status:** proposed

## In short
- The clinic's own fields and short lists are part of its settings.
- A value is stored under the field's name, next to the patient or the visit.
- Patient history is never deleted, only ended or marked as a mistake.
- A visit saves itself as people type. When two devices change it at once, their changes are combined, unless both changed the same part.

## Context
The visit screen needs the clinic-defined fields and lists from [D-0001](0001-clinic-configurable-core.md), a patient history that outlives any one visit, and a screen the doctor types into all day. A doctor and a nurse may have the same visit open ([D-0010](0010-more-clinic-permissions.md)). These choices are hard to change once real records exist.

## Decision
- **Where definitions live.** Field definitions and short lists that only shape the screen (special conditions, symptoms, family history conditions) live in the clinic settings, with OPDly's defaults in code. Catalogues that other records point at, or that carry prices or codes (drugs, tests, procedures), will be tables.
- **Field values** are stored by the field's key next to the record they describe: on the patient (for example blood group) or on the visit (for example weight). A key never changes. A field the clinic removes stops showing, but values already stored are kept.
- **Patient history.** Special conditions and family history are rows on the patient, not on a visit.
  - A condition copies its name from the list when it is recorded, so it keeps its meaning if the list changes later.
  - Entries are never deleted. A condition that is over is marked ended, and an entry made by mistake is marked removed.
- **Saving a visit.**
  - Everything written in a visit is saved as one document, with a version number that goes up by one on every save.
  - Each row carries an ID made by the web app, so a row keeps its identity from one save to the next. Nurse tasks and bills will point at these rows.
  - The web app saves one second after typing stops, and again before finishing or leaving the visit.
  - Each save says which version it started from. A save from an older version is refused, because another device saved in between.
- **Combining changes from two devices.**
  - When a save is refused, the web app fetches the newer version and combines it with its own changes, one part at a time. Each section is a part, and so is each visit field.
  - A part only the other device changed is taken from it. A part only this device changed is kept. Then the save is tried again.
  - If both changed the same part differently, nothing is overwritten. Saving stops, and the screen names the part and asks to reload.
  - An open visit also checks for a newer version every 10 seconds, so changes from another device appear without typing.

## Consequences
- Until the settings screens exist (roadmap slice 10), lists and fields are edited as JSON in the admin panel.
- Changing a field's unit changes the meaning of values already stored. A new unit needs a new field.
- A nurse entering weight while the doctor writes symptoms works without anyone reloading. Two people typing in the same section does not, and one of them reloads and loses what they hadn't saved. Rows inside one section aren't merged.
- Removed entries still hold patient data, so a request to erase a patient's data must cover them ([pre-release checklist](../roadmap.md#pre-release-checklist)).
- Live updates (roadmap slice 7) can replace the 10-second check later.

## Alternatives considered
- **Field definitions and lists as tables:** easier to edit one row at a time in the admin panel. But the defaults would have to be copied into every new clinic, and each list would need its own endpoints.
- **One request per row:** finer-grained, but many more endpoints, and a half-saved visit is harder to reason about.
- **A Save button instead of saving automatically:** simpler, but notes are lost when the doctor forgets to press it.
- **The last save wins:** simplest, but it silently loses notes when two people have the visit open.
- **Stopping at every refused save (the first version of this decision):** safe, but with nurses writing too it would ask people to reload all the time.
