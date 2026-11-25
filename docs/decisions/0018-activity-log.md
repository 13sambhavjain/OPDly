# D-0018: The activity log

- **Date:** 2026-11-26
- **Status:** proposed. Built in prototype slice 9 for the user to review.

## In short
- Every action that changes a patient's record, a bill, the clinic's settings or who may do what goes into an **activity log**, along with logins and prints. Each entry says who did what, when, on which device, and to which visit or patient.
- **The log holds no clinical content.** An entry names rows, conditions and scans by their IDs, and the screen looks them up when it shows the entry. A deleted entry is listed as deleted, without what it said ([D-0011](0011-history-by-reference.md)).
- **Saves aren't logged one by one.** A visit remembers who wrote in which section, and finishing it writes that as one entry. A reopened visit finished again shows what was amended, and by whom.
- The log is a DynamoDB table that the backend can add to and read but not change. Entries are kept for 3 years, then DynamoDB deletes them by itself.
- An entry is saved in PostgreSQL together with the change it describes, then sent to DynamoDB. If DynamoDB can't be reached, entries wait and go with the next change. Nothing is lost, and a change that fails leaves no entry.
- Anyone on staff sees a visit's **history**. Only a doctor sees the clinic's whole log, a day at a time.

## Context
[D-0006](0006-tech-stack.md) chose DynamoDB for an append-only activity log, and the [architecture](../architecture.md) says the backend can add entries but not change or delete them. The [pre-release checklist](../roadmap.md#pre-release-checklist) asks for an activity log kept at least a year (DPDP Rules 2025) and for per-person accountability on shared devices ([D-0003](0003-login-v1.md)). [D-0009](0009-visit-record-storage.md) and [D-0011](0011-history-by-reference.md) left "who changed what" to this log: at meaningful points such as finishing, reopening and amending, not at every autosave, and with deletions logged without what was deleted.

## Decision

### What is logged
- **Visits:** started, finished (where the patient went, the copy chosen, and who wrote in which section), reopened, discarded; a test's result typed, changed or cleared; a task marked done or not done.
- **Bills:** the total changed or put back to the calculated one, locked or unlocked, the cash marked collected or not. Amounts are logged: they aren't clinical, and money is what a log is most often asked about.
- **Hand-offs:** a patient or a section passed to someone, and marked done or open again. The message isn't logged: it can say anything about the patient.
- **Prints:** each PDF printed or downloaded. A print is patient data leaving the app.
- **The patient's record:** details corrected (which ones), patient fields changed (which ones), conditions added, changed, ended or deleted, family history added or deleted, scans added, changed, read again or deleted, and each thing read from a scan that a doctor confirmed, corrected or rejected.
- **The queue:** a walk-in added, a token matched to a record or a new record made for it ([D-0002](0002-patient-matching.md)), QR joining opened, closed or put back on the hours.
- **Logins:** logging in, logging out, logging out other devices, and a wrong password for a real clinic account. A username nobody has isn't logged, because it could be a password typed in the wrong box.
- **The clinic:** each settings change on the Settings screen (permissions, billing, printing, automatic help) with what changed to what, a doctor's details on prints (which ones), a dose rule made live or put back to draft, a prescription set made, changed or deleted.
- **Not logged:** reading a screen, autosaves one by one, calling or skipping a token, edits in the admin panel (Django keeps its own history of those, and slice 10 moves them into the app), and what the extraction service does by itself.

### What an entry holds
- When; who (their ID, and their name and role as they were then); the device; the visit and the patient it is about; the kind of action; and small details: IDs, section names, setting values, amounts.
- **Never what was written about the patient.** A medicine row is named by its ID, and the screen shows the row's name as the visit has it now. A condition or a scan that has since been deleted shows as "since deleted". So a deleted entry is gone from the log too, and erasing a patient's record leaves entries that point at nobody.
- The cost: a row renamed after an entry shows its new name. Keeping the name at the time would keep deleted content in a log that can't be changed.

### Who changed what in a visit
- Each save compares the visit's sections before and after, and adds the person to each section they changed: visit details, symptoms, analysis and notes, medicines, precautions, procedures, tests (the sections of [D-0016](0016-live-updates.md)). A save that changes nothing isn't counted.
- Finishing writes the list into its entry ("Written in: Medicines: Dr. Jain, Nurse Priya") and starts a new one. Reopening and finishing again shows only what changed in between ("since it was reopened").
- Discarding a visit writes the list too, without anything written in the visit.

### The device
- At login, each browser gets a random ID in a cookie that lasts 5 years and that scripts on the page can't read. An entry holds a short code made from it, never the ID itself.
- The code stays the same across logins, so the clinic can tell its devices apart, the shared one included. It says which device, not which person: on the shared nurse account the person stays unknown, as [D-0003](0003-login-v1.md) expects, and that checklist item stays open.
- A browser logged in before this change gets its ID the next time the app opens.

### Where entries are kept
- **DynamoDB, one table.** Each item's key is the clinic and its date, then the time and the entry's ID, so a day's log is one query in time order. Two indexes find a visit's entries and a patient's entries. The whole entry is stored as one piece of text.
- **Written once.** Each write only succeeds when no entry with that key is there, so a write sent twice changes nothing. In production the backend's AWS role may only add items and query them: it has no permission to change or delete one.
- **Kept 3 years, then deleted by DynamoDB itself** (its time to live), not by the backend. The checklist asks for at least a year. 3 years is a guess, borrowed from how long the IMC Regulations 2002 (1.3.1) ask for indoor patients' records to be kept; nothing found sets a period for OPD records. A setting changes it, and refuses less than a year.

### Getting an entry there: an outbox in PostgreSQL
- An entry is first saved in PostgreSQL, in the same transaction as the change it describes. A change that fails leaves no entry, and a change that is kept always has one.
- Once the transaction commits, the backend sends waiting entries to DynamoDB, oldest first. A failure to send never fails the request: the change is already saved.
- If DynamoDB can't be reached, entries wait. Requests then leave it alone for 30 seconds, so a log that is away slows one request, not every one, and the next change after that sends everything waiting. `manage.py send_activity` sends them without waiting for a change.
- A sent entry stays in PostgreSQL for 10 more minutes, because DynamoDB's indexes can take a moment to show a new item. Screens read both places, so a new entry shows at once.
- With no table set up (an empty `ACTIVITY_TABLE`), entries stay in PostgreSQL, and the screens still show them.

### Who sees it
- **A visit's history**, from the visit screen: this visit, or the patient's whole record. Anyone on staff, like the visit itself.
- **The clinic's log**, on the Activity screen: one day at a time, everyone or one person. Doctors only, because it shows every staff member's logins and actions.
- An entry still waiting to reach the log says so. When the log can't be read, the screen says so and shows the entries that wait.

### Locally
- moto stands in for DynamoDB as it does for S3 and SQS. `manage.py cloud_setup`, now in the clinics app, makes the table, and `scripts/services.sh` runs it. moto keeps everything in memory, so stopping it loses the entries sent to it.
- The tests use moto inside the test process.

## Consequences
- **First deployment:** the table with its time to live on, point-in-time recovery and deletion protection; the backend's role limited to adding and querying; and `ACTIVITY_TABLE` set. This joins the roadmap's first-deployment items.
- Someone with full access to AWS or to the database can still change the log. Append-only here means the app can't, not that nobody can.
- Each change that is logged writes one more row in PostgreSQL and makes one request to DynamoDB after it commits.
- A visit row carries its "who wrote where" list between saves.
- The pre-release item "an activity log kept for at least one year" has its design and code; it is done once the production table exists. Per-person accountability on shared devices is still open.

## Alternatives considered
- **Writing to DynamoDB inside the request, before the commit:** a change that then fails would leave an entry for something that didn't happen, and a log that is away would fail every change.
- **Writing after the commit, with no outbox:** simpler, but an entry would be lost whenever DynamoDB was away.
- **Sending entries through SQS:** the queue already exists, but a message could still be lost between the commit and the queue, which is the problem the outbox solves.
- **Logging every autosave:** a visit saves about once a second while someone types, which would bury the meaningful points. The list kept on the visit says who changed which part, without that.
- **Keeping the text of what changed:** a full history, but deleted entries would live on in a log that can't be changed ([D-0011](0011-history-by-reference.md)), and an erasure request couldn't be met.
- **The PostgreSQL table as the log:** one database fewer, but the app's own database user could change or delete entries. [D-0006](0006-tech-stack.md) chose DynamoDB for this.
- **The login session as the device:** no new cookie, but the code would change at every login and when other devices are logged out.

## Open points for review
- 3 years before entries are deleted. The checklist's minimum is 1 year; a shorter time keeps less personal data.
- Prints are logged and screens viewed aren't. A clinic may want to know who opened a patient's record, which would be an entry for every look.
- A row renamed later shows its new name in older entries, the price of keeping no content.
- Bill amounts and setting values are in the log, as the only content kept.
- The clinic's log is doctor-only. It could be a clinic permission, like the others.
- Calling and skipping tokens aren't logged, nor edits in the admin panel.
- The device code tells devices apart but not people. A name the clinic gives each device ("Reception tablet") could come later with per-person login.
