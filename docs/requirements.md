# Requirements: version 1

This document is the source of truth for what version 1 does. The reasons behind each choice are in [design decisions](decisions/README.md).

## Principles

1. **The clinic decides.** Each clinic chooses its fields, lists, rules and which features are on. OPDly ships with sensible defaults that the doctor edits in the app's settings. See [D-0001](decisions/0001-clinic-configurable-core.md).
2. **Manual always works.** Every section has a free-text note. Every automatic feature can be switched off. A clinic can use OPDly purely to store what it writes today.
3. **Suggestions, never decisions.** Anything filled in automatically (doses, extracted fields, prescription sets) stays editable and needs the doctor to confirm.
4. **Warnings can be loud but never block.** The doctor can always proceed.
5. **One clinic now, more later.** Every record belongs to a clinic, and version 1 runs a single one (clinic 1). See [D-0005](decisions/0005-multi-clinic-data-model.md).

## Roles

- Three roles: **patient < nurse < doctor**. A higher role can do everything a lower role can, but not the other way round.
- A clinic chooses the lowest role allowed for these actions ([D-0008](decisions/0008-clinic-permissions.md), [D-0010](decisions/0010-more-clinic-permissions.md)). Defaults are in brackets:
  - call a patient (doctor)
  - start a visit (doctor)
  - open and close QR joining (nurse)
  - write in a visit (doctor)
  - change special conditions and family history (doctor)
  - correct a patient's details and patient fields (nurse)
  - add scans to a patient's record (nurse)
- Finishing a visit is always the doctor's. A doctor changes the permissions on the Settings screen.
- Only a doctor sees the clinic's whole activity log (§11).
- Login in version 1 is described in [D-0003](decisions/0003-login-v1.md).

## 1. Queue

- Patients join by scanning a QR code at the clinic. Nurses add walk-ins themselves. Both go into **one queue**.
- Tokens are unique and sequential. The queue resets daily or at times the clinic sets.
- Tokens that were skipped or missed are handled explicitly.
- Tokens expire, so the same person can't join twice.
- Joining by QR is only open during OPD hours. Staff can open or close it by hand for the day, for example when the doctor is late; the next day it follows the OPD hours again.
- Staff can add walk-ins at any time. A clinic can limit walk-ins to OPD hours too.
- If a phone that already joined sends the same name again in the same session, the patient gets the same token back. Different names from one phone are allowed, so a parent can register several children.
- The QR code is shown on a screen in the clinic and changes daily, with the day's code built in. A patient can also type the code by hand.
  - Still to be decided after the doctor's review: keep the daily QR, or print one fixed QR and have patients type the day's code (or no code at all). A fixed QR with no code would let people join from home.
- The doctor sees the queue with basic details and chooses who goes next. The doctor can optionally notify the patient, through a live status page on the patient's phone or a notification, or simply call the name.
- The status page link shows only the token number, because links get forwarded. The patient's name appears only on the phone that filled in the form, read from that phone and never sent by the server, so a parent who registered several children can tell their tokens apart.
- Every queue rule above is a clinic setting.
- Screens update by themselves, within a moment of a change: the queue, the waiting-room screen, the status page, an open visit and the Tasks screen. Without a live connection they check every few seconds instead. See [D-0016](decisions/0016-live-updates.md).

## 2. Patient details and matching

- **Form fields:** name, date of birth (with an "approximate" option), gender, place, phone, "visited before?", and the patient ID if known.
- Phone is optional by default, and a clinic can make it required.
- The form is available in **Hindi and English**.
- **Matching:** OPDly finds possible earlier records and shows them **only to staff**. A nurse confirms the match. Records are never merged automatically. See [D-0002](decisions/0002-patient-matching.md).
- Staff can correct a patient's details (name, date of birth, gender, place, phone) from the queue or the visit screen. The patient ID never changes.
- **Patient ID:** each patient gets an internal clinic ID, never an Aadhaar number. It is printed on prescriptions (also as a QR code) so the next visit is quick.

## 3. Visit screen

- **Header:** name, age (calculated from date of birth), gender and ID, with the patient's ongoing special conditions beside them.
- **Special conditions** are picked from the clinic's list, or typed if they aren't on it. For example, pregnancy records the last-period date and shows weeks and due date. A condition can have fields of its own, such as what a drug allergy is to.
- **Family history:** conditions such as diabetes or hypertension in a parent, sibling or child, recorded with the relation.
- Special conditions and family history belong to the patient's record, so they carry over to every visit.
  - A condition that is over is marked ended and stays on the record as past.
  - An entry made by mistake is deleted. Deleting asks for confirmation, warns that the entry is gone for good, and can't be undone.
  - A special condition from the clinic's list shows the list's current name, so renaming a list item renames it on every record. Renaming is only for fixing the wording; a new meaning needs a new list item. Family history keeps the name as typed or picked.
  - A past visit shows the history as it stood on its date: conditions added by then and not yet ended, and family history added by then ([D-0011](decisions/0011-history-by-reference.md)).
- **Clinic-defined fields** are either recorded at each visit (for example weight and BP) or kept on the patient's record (for example blood group). A clinic can make a field required before the visit is finished.
- A number can be recorded in one of its field's units, and is stored with that unit, so changing the default unit later doesn't change old values. Each unit has its own range. Temperature is in °C by default, and can be switched to °F on the screen; each device remembers the unit it used last for a field.
- For returning patients, **past records load automatically**.
- The screen then has these sections, each with its own free-text note:
  - symptoms, each with how long it has lasted
  - analysis and notes
  - medicines, each with dose, how often, when and for how long
  - precautions
  - procedures
  - tests
- A visit that isn't finished can be discarded when the patient leaves before the checkup. Its token goes back to "missed". Finished visits can't be deleted.
- One visit covers the patient's stay in the OPD that day, for example going for a test and coming back with the result. A doctor can reopen a visit finished the same day; a new problem gets a new token and a new visit. See [D-0014](decisions/0014-billing-and-handoff.md).
- While a visit is in progress, everything in it can be changed. The visit is saved as people type. If a doctor and a nurse change different sections at the same time, both changes are kept. If they change the same section, the screen says so and asks to reload, instead of overwriting either copy. See [D-0009](decisions/0009-visit-record-storage.md).
- One device edits a section at a time. The others see who is editing it, the section is read-only for them, and they can ask for it. It passes over when the editor agrees or stops typing, and is free for anyone 20 seconds after the last keystroke. See [D-0016](decisions/0016-live-updates.md).
- Who may write in a visit and in the patient's history is a clinic permission (see Roles). Everyone on staff can read them.
- **Prescription sets:** the doctor's own sets, starting from a ready-made list the doctor can edit. Sets are suggested by symptom tags the doctor assigns. There is also "repeat last prescription". See [D-0013](decisions/0013-prescription-sets-and-tests.md).
  - Using a set adds the medicines, precautions, procedures and tests the visit doesn't have yet. A medicine without a dose in the set gets one as if picked (§4).
  - A doctor makes sets on the Sets screen, or saves a visit's prescription as a set.

## 4. Medicines and dose rules

- The doctor maintains the list of drugs and combinations, with their generic ingredients, usual dose, timing, duration and precautions. A medicine no longer used is turned off, not deleted.
- **Dose rules** can use age, gender, special conditions and any of the clinic's fields, together, with exceptions. A rule gives a fixed dose or a dose per kg of weight (with a maximum), and can add a warning. See [D-0012](decisions/0012-medicines-and-dose-rules.md).
  - A medicine's rules are read in order and the first that fits is used. When none fits, the usual dose applies.
  - If a rule needs something that isn't recorded, such as the weight, OPDly asks for it rather than using another rule.
- When a medicine is added, the dose fills in automatically, with how it was worked out, and stays editable. If the rules later suggest a different dose, it is offered, never applied by itself.
- Each rule can be tried on sample patients before it goes live. Only a doctor makes a rule live, and a changed rule goes back to draft.
- Optional starter lists are available. The clinic decides its actual list.
- Optionally, OPDly warns about **banned fixed-dose combinations**. The warning is loud and never blocks.

## 5. Tests

- Tests are added from the clinic's test list, and their prices feed into the bill. A test's instructions for the patient (such as fasting) go into its note.
- In version 1, results are attached as scans or typed in by the doctor. A lab module comes later (see [roadmap](roadmap.md)).
  - A typed result belongs to its test and can be added at any time, also after the visit is finished, for example when the patient brings the report to a later visit.
  - A scan of the report can be attached to its test in the same way (§9).

## 6. Hand-off

- When the visit is done, the doctor sends it either to the nurses or straight to the patient, choosing each time. It can go to every nurse or to one staff member, with a message.
- A patient sent to the nurses sees "go to the nurse" on their status page until the nurses mark them done.
- **Nurse task list:** medicines to give, procedures to do and precautions to explain, each marked done as it's completed, by whoever did it, also after the visit is finished.
  - A task whose row changes after it was marked done (a new dose, say) is no longer done, and shows as updated, so it is done again.
  - Marking a patient done with tasks not ticked asks first, naming them; it can still be done.
- Anyone on staff can pass the patient, or one section of the visit, to someone else for attention, with a message. It shows on their task list until marked done. It doesn't change who may write in the visit. See [D-0014](decisions/0014-billing-and-handoff.md).

## 7. Billing

- The cost is calculated automatically from medicines, procedures and tests, using the prices on the clinic's lists, plus an optional consultation fee. Rows without a price are named under the bill. Prices are copied when the visit is finished, so changing a list later doesn't change old bills.
- The doctor can change the total and **lock** it. Nurses can't edit a locked cost.
- Whether nurses see the cost at all is a clinic setting.
- The doctor marks the cash as collected before handing off to the nurses. If the doctor didn't take it, whoever sees the cost marks it later. A total marked collected can't be changed until that is undone.
- See [D-0014](decisions/0014-billing-and-handoff.md).

## 8. Prescription output

- When finishing a visit, the doctor chooses whether the patient gets a copy, optionally including older records. Sent straight home, the copy is printed then; sent to the nurses, they print it from the Tasks screen.
- Output is **A4 print**, or a **PDF download** when no printer is connected. Anyone on staff can print a visit at any time.
- The **patient's copy** leaves out what the clinic chooses; by default the analysis and notes and the family history. A clinic-defined field can be left off it too. The **full record**, for the clinic, has everything. See [D-0015](decisions/0015-prescription-output.md).
- The page has the clinic's name and the lines it sets (such as the address), the doctor's name and qualifications, and the patient ID as text and as a QR code. Medicines show their generic names.
- The doctor's registration number goes on prescriptions and receipts. This is a legal requirement and is tracked in the [pre-release checklist](roadmap.md#pre-release-checklist). Each doctor can choose not to print it.
- Staff who see the cost can print the bill as a receipt, with the prescription or on its own.
- Labels on the print are in English for now; Hindi comes later.

## 9. Importing old records

- Scans are saved with the patient's record and marked **external / scanned**: a photo or a PDF of an old prescription or report, with its kind, whom it is from, the date on it and the clinic's own note.
- Automatic reading of a scan produces **suggestions marked unverified** until a doctor confirms, corrects or rejects each field. What is read stays on the scan; nothing is copied into a visit. See [D-0004](decisions/0004-automatic-assistance-scope.md) and [D-0017](decisions/0017-scans-and-extraction.md).
- Handwritten documents are not read automatically in version 1. They are still saved.
- A scan added by mistake can be deleted for good. Once something on it is confirmed, only a doctor can delete it.
- A clinic can switch automatic reading off. Scans are saved either way.

## 10. Voice and text entry

- Voice typing from the device's keyboard works in every field.
- A "fill from text" box takes dictated or typed text and turns it into suggested fields, such as symptoms and durations, medicines and tests. Each is added to the visit only when chosen, and stays editable there. What isn't recognised is offered as a note. A clinic can switch it off. See [D-0017](decisions/0017-scans-and-extraction.md).

## 11. Activity log

- OPDly records who did what: visits started, finished, reopened and discarded; test results; tasks marked done; bills changed, locked and collected; hand-offs; prints; changes to the patient's record and scans; walk-ins and matches; logins; and changes to the clinic's settings. See [D-0018](decisions/0018-activity-log.md).
- Saving as people type isn't recorded save by save. Finishing a visit records who wrote in which section, and finishing it again after reopening records what was amended.
- The log holds no clinical content. An entry names what it is about as the record has it now, and an entry deleted from the record shows only that something was deleted.
- Each entry says which device it came from. On a shared device it can't say which person ([D-0003](decisions/0003-login-v1.md)).
- Entries can't be changed or deleted in the app, and are kept for at least a year.
- Anyone on staff sees a visit's history and the patient's, from the visit screen. A doctor sees the clinic's log a day at a time, for everyone or one person.

## Assumptions for version 1

- The clinic has internet. A basic offline mode is planned for later.
- Only A4 printing is supported. Printing goes through the browser's PDF viewer, or a PDF app on phones that download the PDF.
- There is one clinic.
- The screen showing the day's QR code is a staff phone with its own screen lock, operated by nurses or the doctor. It is logged in as staff, so it is never left unlocked where patients can use it. A screen left facing patients on its own (a mounted TV or tablet) would first need a display-only login.

## Glossary

| Term | Meaning |
|---|---|
| Visit | One patient's stay in the OPD on one day, from queue to hand-off. A doctor can reopen it the same day |
| Token | A patient's place in a day's queue |
| Order | A medicine, procedure, test or precaution the doctor adds to a visit |
| Dose rule | A rule on a medicine: conditions on the patient lead to a suggested dose, a warning, or both. A draft until a doctor makes it live |
| Task | One thing a nurse must do for an order: a medicine to give, a procedure to do or a precaution to explain |
| Hand-off | A patient, or one section of a visit, passed to the nurses or one staff member, shown on their Tasks screen until done |
| Clinic settings | Everything the clinic decides: fields, lists, rules and switches |
| Activity log | The record of who did what and when, which can't be changed in the app |
| LMP | Last menstrual period date, used to calculate pregnancy weeks and due date |
