# D-0011: Past visits read the patient's history by date, and unfinished visits can be discarded

- **Date:** 2026-11-07
- **Status:** accepted
- **Supersedes in part:** [D-0009](0009-visit-record-storage.md): "when a visit is finished, it keeps a copy of the patient's conditions, family history and patient fields", and "only an administrator can change or erase those copies".

## Context
D-0009 had each finished visit keep a copy of the patient's history, so that an old visit shows what the record said at the time. Then the user decided that deleting an entry means it is gone everywhere, and asked why visits would keep copies rather than point at the patient's record. Without a need to keep deleted entries, the copies only served to show conditions that have since ended. Each condition's dates can do that.

Separately, a patient sometimes leaves after their visit was started, without a checkup, and the started visit should not stay in their record.

## Decision
- **The history is stored once, on the patient.** A past visit shows it as it stood on the visit's date:
  - special conditions added on or before that date, and not ended before it
  - family history added on or before that date
  - patient fields (such as blood group), as they are now
- **Deleting is for good.**
  - Deleting a special condition or a family history entry removes it from the current record and from every past visit's view.
  - It asks for confirmation, with a warning that the entry is gone for good. There is no undo.
  - A condition that is over is marked ended instead, and stays.
- **Corrections show everywhere.** A corrected entry, such as a fixed LMP, shows its new value on past visits too. Who changed what belongs to the activity log (roadmap slice 9). The log records that an entry was deleted, not what it said, so a deleted entry is really gone.
- **Discarding an unfinished visit.**
  - When a patient leaves after their visit was started but before the checkup, the visit can be discarded. Whoever may start a visit ([D-0008](0008-clinic-permissions.md)) may discard one.
  - Discarding asks for confirmation if anything was written in the visit. It deletes the visit and its rows, and puts the token back to "missed", so the patient can rejoin the queue if they come back.
  - Finished visits can't be deleted in the app.

## Consequences
- There are no copies to store, and an erasure request has nothing extra to cover.
- A past visit doesn't show an entry's old value after a correction, nor an entry deleted later.
- A condition shows on visits from the day it was entered in OPDly, not from when the patient actually got it. That is what the clinic knew at the time.

## Alternatives considered
- **Copies kept by finished visits (D-0009):** an exact record of what the doctor saw, but extra data, and it conflicts with "deleted means gone".
- **Keeping every change, and rebuilding the record for any date:** exact past views, but much heavier, and it keeps deleted entries.
- **Hiding a discarded visit instead of deleting it:** it keeps an empty visit in the patient's record for no use.
