# D-0009: How the visit record is stored and saved

- **Date:** 2026-10-25, revised 2026-10-27 (merging changes from another device) and 2026-10-30 (the user's review)
- **Status:** accepted on 2026-10-30, after the user's review. Superseded in part by [D-0011](0011-history-by-reference.md): finished visits don't keep copies of the history. The parts that were marked *to build* were built on 2026-11-07, in the slice 2 follow-up. [D-0016](0016-live-updates.md) adds to it: a newer version arrives by a live update, with the 10-second check kept for when none can, and one device edits a section at a time.

## In short
- OPDly is built for one clinic. Every rule is still read through the clinic, so making a fixed rule into a clinic setting later is a small change.
- A value is stored under the field's name, with its unit when it has one.
- A patient's current record can be corrected or emptied. Each finished visit keeps its own copy of what the record said at the time.
- A visit saves itself as people type. When two devices change it at once, their changes are combined, unless both changed the same part.

## Context
The visit screen needs the fields and lists from [D-0001](0001-clinic-configurable-core.md), a patient history that outlives any one visit, and a screen the doctor types into all day. A doctor and a nurse may have the same visit open ([D-0010](0010-more-clinic-permissions.md)). These choices are hard to change once real records exist.

## Decision

### Fields and lists: one clinic now, the clinic seam kept
- Version 1 serves one clinic and has no screens for per-clinic setup (those are roadmap slice 10).
- OPDly's fields and short lists are defaults in code. A clinic's own changes, if any, override them. All code reads them through the clinic (`clinic.get_settings()`) and never reads the defaults directly.
- The model is a class attribute and an instance attribute in Python: the default is on the class, a clinic's own value is on the instance, and code always reads through the instance. Turning a fixed rule into a clinic setting means adding one setting with a default. No code that reads it changes, and no data migrates.
- Short lists that only shape the screen (special conditions, symptoms, family history conditions) are settings. Catalogues that other records point at, or that carry prices or codes (drugs, tests, procedures), will be tables, each row belonging to a clinic.

### Field values
- A value is stored under the field's key, next to the record it describes: on the patient (for example blood group) or on the visit (for example weight). A key never changes. A field that is removed stops showing, but values already stored are kept.
- a number field can allow several units, the first being the default, each with its own range. Its value is stored with its unit, for example `{"value": 37.8, "unit": "°C"}`. Temperature allows °C (the default) and °F, chosen on the screen per value. Old values keep their meaning whatever the default becomes. Dose rules (slice 3) convert to one unit before they compare.

### Patient history
- Special conditions and family history are rows on the patient, not on a visit.
- a condition picked from the list points at the list item by its key, and shows the item's current name. Renaming "Thyroid disorder" to "Hypothyroidism" renames it everywhere on the current record. The name is also kept with the row, for when the item has since been removed from the list. A condition typed by hand keeps its own name.
- a condition that is over is marked **ended** and stays on the record as past. One added by mistake is **deleted** for real. This replaces the "marked removed but kept" rule of the first version.
- *Superseded by D-0011:* when a visit is finished, it keeps a copy of the patient's conditions, family history and patient fields as they were. Old visits show what the doctor saw, even after the current record changes or an entry is deleted. Only an administrator can change or erase those copies, for example for a request to erase a patient's data.

### Saving a visit
- Everything written in a visit is saved as one document, with a version number that goes up by one on every save. A version is like a commit number, but the history of each save isn't kept. Who changed what and when goes into the activity log (roadmap slice 9), recorded at meaningful points rather than on every autosave.
- While a visit is in progress, everything in it can be changed.
- Each row carries an ID made by the web app, so a row keeps its identity from one save to the next. Nurse tasks and bills will point at these rows.
- The web app saves one second after typing stops, and again before finishing or leaving the visit.
- Each save says which version it started from. A save from an older version is refused, because another device saved in between.

### Combining changes from two devices
- When a save is refused, the web app fetches the newer version and combines it with its own changes, one part at a time. Each section is a part, and so is each visit field.
- A part only the other device changed is taken from it. A part only this device changed is kept. Then the save is tried again.
- If both changed the same part differently, nothing is overwritten. Saving stops, and the screen names the part and asks to reload.
- An open visit also checks for a newer version every 10 seconds, so changes from another device appear without typing.

## Consequences
- Changing a fixed rule into a clinic setting stays cheap only while every read goes through the clinic. That is a coding rule.
- With units stored, a clinic or a doctor can prefer °F later without making old values wrong.
- An entry deleted from the current record still appears in visits finished while it was there. That is the honest record of what the doctor saw. A wrong-patient entry is removed from those copies only by an administrator.
- A request to erase a patient's data must cover the visits' copies too ([pre-release checklist](../roadmap.md#pre-release-checklist)).
- Two people typing in the same section at once still stops one of them. A way to ask for a section is planned with live updates (roadmap slice 7).

## Alternatives considered
- **Per-clinic setup screens now:** not needed for one clinic. Slice 10 adds them on top of the same settings.
- **Field definitions and lists as tables:** easier to edit one row at a time in the admin panel, but the defaults would have to be copied into each new clinic.
- **A new field for each unit (the first version of this decision):** simple, but switching the default unit would make old values wrong.
- **Removed entries hidden but kept (the first version):** it kept everything, but it mixed "over" and "a mistake" with "gone". Visit copies keep history without that.
- **Copying the name only, not pointing at the list:** a renamed list item would leave old names on current records.
- **One request per row:** finer-grained, but many more endpoints, and a half-saved visit is harder to reason about.
- **A Save button instead of saving automatically:** notes are lost when the doctor forgets to press it.
- **The last save wins:** it silently loses notes when two people have the visit open.
- **Stopping at every refused save:** safe, but with nurses writing too it would ask people to reload all the time.
