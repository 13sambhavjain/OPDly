# Changelog

All notable changes to this project are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Version 1 requirements, first design decisions, roadmap and ideas backlog.
- Tech stack decision (D-0006) and architecture overview.
- Contained local development environment in `./env` (D-0007), with setup scripts and a development guide.
- Prototype slice 1: foundation and queue.
  - Backend (Django + Django Ninja) with clinics, the place hierarchy, clinic settings with defaults, staff logins and roles, patients, queues and visits. Every record carries a clinic ID.
  - Public QR form in Hindi and English, with the day's join code, OPD hours, a rate limit, and a patient status page.
  - Staff queue: walk-ins, match suggestions that a nurse confirms, call, skip, missed, back to queue, cancel, start and finish a visit.
  - Waiting-room screen with the day's QR code and the numbers being called.
  - Web app (React, TypeScript, Vite, Tailwind CSS, shadcn/ui, TanStack Query, React Hook Form, Zod) with types generated from the API schema.
  - API tests against PostgreSQL, and a seed command with made-up demo data.
- Clinic permission settings (D-0008): the lowest role allowed to call a patient, start a visit, or open and close QR joining.
- Staff can open or close QR joining by hand for the day; the next day it follows the OPD hours again.
- Prototype slice 2: the visit screen.
  - Six sections (symptoms, analysis and notes, medicines, precautions, procedures, tests), each with its own note. The visit saves as the doctor types, and a save from an out-of-date copy on another device is refused.
  - Clinic-defined fields with types, units, ranges and a required option, recorded at each visit (default: weight, temperature, pulse, BP, SpO2) or on the patient's record (default: blood group).
  - Special conditions from the clinic's list, with fields of their own. Pregnancy shows weeks and the due date from the last period. Conditions can be ended, and entries made by mistake are removed from view but kept.
  - Family history with the relative's relation.
  - Past visits show every section.
- The patient's name on their own phone's status page, read from that phone only.
- Three more clinic permissions (D-0010): writing in a visit, changing the patient's history, and correcting a patient's details. A Settings screen where a doctor changes every permission.
- Staff can correct a patient's details from the queue or the visit screen.
- A visit open on two devices combines their changes section by section, and refreshes every 10 seconds (D-0009).
- Slice 2 follow-up (D-0009, D-0011):
  - Numbers are stored with their unit, and a field can offer several units, each with its own range. Temperature is in °C by default and can be switched to °F; each device remembers the unit it used last. Values saved before keep the unit they were recorded in.
  - A special condition from the clinic's list shows the list's current name.
  - Past visits show the special conditions and family history as they stood on the visit's date, including pregnancy weeks on that date.
  - An unfinished visit can be discarded when the patient leaves before the checkup. Its token goes back to "missed".
- Prototype slice 3: medicines and dose rules (D-0012, proposed).
  - The clinic's medicine list, with generic ingredients, a usual dose and instructions, kept in the admin panel for now, and an optional starter list of common OPD medicines (names and strengths only).
  - Dose rules: conditions on age, gender, special conditions and clinic fields lead to a fixed dose or a dose per kg (rounded, with a maximum), and can add a warning. A rule that needs a value not recorded asks for it instead of falling through. When no rule fits, the usual dose applies.
  - A Medicines screen shows each medicine's rules in words and tries them, drafts included, on sample patients or one the doctor describes. Only a doctor makes a rule live; a changed rule goes back to draft.
  - Picking a medicine in a visit fills in its dose, with how it was worked out, and the rest of its instructions. A different suggestion later is offered with a button, never applied by itself.
  - A loud, never-blocking warning for medicines with the ingredients of a banned fixed-dose combination, which a clinic can turn off. The list itself is empty until a maintained source is chosen.
- Prototype slice 4: prescription sets and tests (D-0013, proposed).
  - Prescription sets of medicines, precautions, procedures and tests, tagged with symptoms. A visit suggests the sets matching its symptoms; using one adds the rows the visit doesn't have yet, and a medicine without a dose gets one from its rules.
  - "Repeat last prescription" adds the rows of the patient's newest past visit that has any.
  - A Sets screen where a doctor makes, changes and deletes sets, and "Save as a set" in a visit (leaving out doses worked out for that patient unless asked).
  - The clinic's test list, with instructions and prices, kept in the admin panel for now. Picking a test copies its instructions into its note.
  - Test results typed in on the test, also after the visit is finished and from a later visit's past visits.
  - Optional starter lists of tests and sets, loaded with the medicines by `load_starter_lists`.
- Prototype slice 5: billing and hand-off (D-0014, proposed).
  - Prices on medicines, and a procedure list with instructions and prices (admin panel for now; a starter list without prices). Picking a procedure in a visit or a set links it and copies its instructions.
  - A visit's bill from the priced medicines, procedures and tests, and an optional consultation fee. Rows without a price are named. Prices are copied when the visit is finished.
  - Nurses and doctors change the total; a doctor locks it; whoever sees the cost marks the cash collected. A fixed total shows when the rows now add up to something else.
  - A clinic setting, on the Settings screen with the fee, decides whether nurses see the cost.
  - Finishing a visit sends the patient to the nurses (all of them or one person, with a message) or straight to the patient, with the bill shown first.
  - A Tasks screen with the nurse task list: medicines to give, procedures to do and precautions to explain, each ticked by whoever did it. The Tasks tab counts what is waiting.
  - A ticked task whose row changes (a new dose, say) is unticked and shown as updated, and its hand-off comes back on the list. Marking a hand-off done with tasks unticked asks first.
  - Anyone on staff can pass the patient, or one section of the visit, to someone else with a message.
  - A doctor can reopen a visit finished the same day; its token goes back to the doctor.
- Prototype slice 6: printed prescriptions and receipts (D-0015, proposed).
  - A visit prints as an A4 PDF, opened to print or downloaded: the patient's copy, or the full record for the clinic, optionally with earlier visits and a receipt page. Staff who see the cost can print the receipt on its own.
  - A clinic setting chooses what the patient's copy shows, part by part (by default not the analysis and notes or the family history), and a clinic field can be left off it.
  - The finish dialog asks whether the patient gets a copy and with which earlier visits. Sent home, the print dialog opens; sent to the nurses, the Tasks screen offers to print it.
  - The letterhead: the clinic's name and lines it sets, the doctor's name, qualifications and registration number (each doctor fills them in on the Settings screen and chooses whether the number is printed), the patient ID as a QR code, and generic names under medicines.
  - Pango joins `./env`, for WeasyPrint.
- Prototype slice 7: live updates (D-0016, proposed).
  - The queue, the waiting-room screen, the status page, an open visit and the Tasks screen update within a moment of a change, through server-sent events and Redis. An event only says what changed; the screen fetches it through the API.
  - Screens check every 60 seconds for what no event announces. Without a live connection, they check as often as before.
  - One device edits a section of a visit at a time. Others see who has it, read-only, and can ask for it; it passes over when the editor agrees or stops typing, and is free 20 seconds after the last keystroke.
  - A prescription set waits while someone else has a section it writes in, and finishing warns when someone else is still editing.
  - A patient sent to the nurses sees "go to the nurse" on their status page, in Hindi and English, until the nurses are done.
- Prototype slice 8: scans and fill from text (D-0017, proposed).
  - Scans on the patient's record: a photo or PDF of an old prescription or report, marked external, with its kind, whom it is from, its date and a note. The browser uploads it straight to S3 by a signed link; a new permission, nurses by default, decides who adds scans.
  - A scan can be attached to a test as its result.
  - A new scan is read automatically into suggestions marked "not checked", each with the text it was read from. A doctor confirms, corrects or rejects each one; a confirmed date becomes the document's date.
  - "Fill from text" in a visit: typed or dictated text comes back as suggested symptoms, medicines, tests, precautions, procedures and notes, each added only when chosen.
  - The extraction service, a separate FastAPI program, takes jobs from SQS and answers with suggestions the backend checks. Its first provider reads by pattern, with Tesseract for photos.
  - A doctor switches reading scans and fill from text on or off on the Settings screen.
  - moto stands in for S3 and SQS locally, started by `scripts/services.sh`; Tesseract joins `./env`.
- A button on the login page shows or hides the password as it is typed.
- Prototype slice 9: the activity log (D-0018, proposed).
  - Who did what is recorded: visits started, finished, reopened and discarded; test results; tasks; bill changes; hand-offs; prints; changes to the patient's record and scans; walk-ins and matches; logins, including wrong passwords; settings, dose rules and prescription sets.
  - Saving as people type isn't recorded save by save: finishing a visit records who wrote in which section, and finishing it again after reopening records what was amended.
  - Entries hold no clinical content. A row or condition is named as the record has it now, and a deleted one only as deleted.
  - Each entry names the device it came from, by a code that stays the same across logins.
  - The log is a DynamoDB table the backend only adds to and reads, keeping entries 3 years. Entries are saved in PostgreSQL with their change and sent once it commits, so none is lost while DynamoDB is away.
  - "History" on the visit screen shows the visit's entries or the patient's whole record. A doctor's Activity screen shows the clinic's log a day at a time, for everyone or one person.
  - moto stands in for DynamoDB locally too; `manage.py cloud_setup` moved to the clinics app and makes the table.
- Prototype slice 10: settings screens (D-0019, proposed).
  - The Settings screen has tabs. A doctor changes OPD hours, when token numbers restart, walk-ins outside OPD hours, the status page and whether the QR form asks for a phone; the visit and patient fields, with their types, units, ranges and choices; special conditions with their own fields, symptoms and family history conditions; the sample patients; and the tests and procedures with their prices.
  - On the Medicines screen a doctor adds and changes medicines, and adds, changes, reorders and deletes their dose rules. A changed or moved live rule goes back to draft, and so do a medicine's per-kg rules when its strength changes.
  - A change is refused, with the reason, when it would stop a live dose rule working, remove a special condition patients still have, or change the type of a field that already holds values.
  - Every change goes in the activity log.
- Hosting on AWS (D-0020, proposed), written but not yet applied:
  - A `Dockerfile` with three images: the backend, the extraction service, and Caddy serving the web app over HTTPS and passing the API to the backend.
  - `deploy/`: the server's Docker Compose file, a deploy script and hourly housekeeping.
  - `infra/`: Terraform for one EC2 server, RDS PostgreSQL with backups, the scans bucket, the extraction queue, the activity table, image registries, settings and secrets in SSM Parameter Store, logs, alarms and a monthly budget.
  - GitHub Actions: CI on every push, and a deploy started by hand that signs in to AWS without stored keys.
  - `setup_clinic` makes a clinic and its first doctor's login on a new server; `clean_pending_scans` deletes uploads abandoned for a day; `/api/health` says whether the backend reaches its database.
  - A deployment guide, `docs/deployment.md`.
- A web app manifest and an OPDly icon, so phones offer to install it.

### Changed
- The backend runs on Uvicorn, for its live updates. `runserver` still works, without them.
- The QR form lets patients through when Redis is away, rather than failing because it can't count its rate limit.
- The QR form, editing claims and new visit rows work on a page that isn't secure (plain `http://` by the computer's address, as when a phone on the Wi-Fi opens the development server). They used `crypto.randomUUID`, which such pages don't have.
- Medicines, dose rules, tests and procedures are changed in the app instead of the admin panel, which now only holds staff logins.
- Production settings: with `DJANGO_HTTPS` on, cookies are sent over HTTPS only, plain HTTP is redirected and browsers are told to keep to HTTPS. Errors are logged to the console. The backend refuses to start without `DJANGO_DEBUG` if its secret key is the local one. The interactive API docs are served only in development.
- `seed_demo` runs only with `DJANGO_DEBUG` on.
- Deleting a special condition or a family history entry now deletes it for good, after a confirmation, and from past visits too (D-0011). A condition that is over is marked ended instead. Entries that were marked removed before are deleted.

### Fixed
- The QR form's rate limit now counts the address the proxy saw: `NUM_PROXIES` was read under a name Django Ninja doesn't use.
