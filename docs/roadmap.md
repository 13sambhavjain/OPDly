# Roadmap

## Phases

| Phase | Goal | Status |
|---|---|---|
| 0. Design | Requirements, design decisions, tech stack | done |
| 1. Prototype | Version 1 [requirements](requirements.md) working end to end, with made-up data | done; ready to host ([deployment](deployment.md)) |
| 2. Clinic trial | Clinic 1 uses it day to day, and the doctor's feedback drives changes | — |
| 3. Pre-release | Every item in the checklist below done before real patient data goes in | — |
| Later | Items below, in an order chosen from feedback | — |

## Phase 1 slices

The prototype is built one slice at a time. Each slice works end to end before the next starts.

| Slice | Covers ([requirements](requirements.md)) | Status |
|---|---|---|
| 1. Foundation and queue | Project setup, data model, staff login, QR join (Hindi and English), walk-ins, match checking, queue actions, waiting-room screen, patient status page (§1, §2) | done |
| 2. Visit screen | Header, special conditions, family history, past records, the six sections, clinic-defined fields (§3), and the patient's name on their own phone's status page (§1). Follow-up: units, list names, ended vs deleted, past visits by date, discarding a visit ([D-0009](decisions/0009-visit-record-storage.md), [D-0011](decisions/0011-history-by-reference.md)) | done |
| 3. Medicines and dose rules | Drug list, rule format, filled-in doses, trying rules on sample patients, banned-combination warning (§4, [D-0012](decisions/0012-medicines-and-dose-rules.md), proposed) | done |
| 4. Prescription sets and tests | Sets by symptom tag, repeat last prescription, test list, typed test results (§3, §5, [D-0013](decisions/0013-prescription-sets-and-tests.md), proposed) | done |
| 5. Billing and hand-off | Cost, lock, cash collected, nurse task list, the procedure list, passing a patient or a section to someone, and one visit per stay with reopening (§6, §7, [D-0014](decisions/0014-billing-and-handoff.md), proposed) | done |
| 6. Prescription output | A4 PDF of the patient's copy or the full record, with earlier visits and a receipt; what the patient's copy shows; the doctor's details and registration number (§8, [D-0015](decisions/0015-prescription-output.md), proposed) | done |
| 7. Live updates | Server-sent events through Redis, with a slow check kept for what no event announces (§1), asking for a section someone else is editing (§3), and "go to the nurse" on the status page (§6, [D-0016](decisions/0016-live-updates.md), proposed) | done |
| 8. Scan import and fill from text | Scans on the patient's record in S3, read automatically into suggestions a doctor confirms, a scan as a test's result, "fill from text" in a visit, and the extraction service taking jobs from SQS with a first provider that reads by pattern and Tesseract (§5, §9, §10, [D-0017](decisions/0017-scans-and-extraction.md), proposed) | done |
| 9. Activity log | Who did what, kept in DynamoDB where it can't be changed: a visit's history at meaningful points (finish, reopen, amend), the patient's whole record, and the clinic's log by day for the doctor, with each entry's device; no clinical content, so a deleted entry is gone (§11, [D-0018](decisions/0018-activity-log.md), proposed) | done |
| 10. Settings screens | The doctor edits the queue, fields, lists and switches in the app instead of the admin panel (D-0001), including medicines, dose rules and sample patients (D-0012), and the test and procedure lists and prices (D-0013, D-0014). A change that would break a live dose rule, a condition patients have, or a field's stored values is refused ([D-0019](decisions/0019-settings-screens.md), proposed). With it, the hosting setup: images, Terraform for AWS, CI and a deploy workflow ([D-0020](decisions/0020-hosting.md), proposed) | done |

**Before the clinic trial: review D-0012** (dose rules, proposed; the user postponed the review on 2026-11-07). The open point: when no rule fits, the usual dose applies, so a gap between rules (weight 10–20 kg and 20–40 kg, nothing for a 7 kg baby) falls through to the usual dose. Options: warnings collect while doses decide, and a medicine with dose rules gets no dose when none fits (recommended); back to "no rule fits, no dose"; or keep it.

**Review D-0014** (billing and hand-off, proposed) when the user chooses. Points to raise: one price per medicine with no quantity; nurses see the cost by default; the consultation fee (an addition); cash collected offered but not required before handing off; one visit per stay with a same-day reopen instead of a "New visit" button; passing a section gives no write access.

**Review D-0015** (printed prescriptions, proposed) when the user chooses. Points to raise: what the patient's copy shows by default (everything except analysis and notes and family history); the registration number printed unless the doctor turns it off.

**Review D-0016** (live updates and editing a section, proposed) when the user chooses. Points to raise: the 20-second and 8-second timings; a section read-only while someone else has it, rather than only showing who has it; visit details counting as one section; passing a section not handing over editing it.

**Review D-0017** (scans, fill from text and the extraction service, proposed) when the user chooses. Points to raise: only a doctor confirms what was read (it could be a clinic permission); confirmed fields stay on the scan rather than feeding the patient's medicines or a test's result; "Add all" in fill from text but not for scans; which external provider to measure first, on made-up documents.

**Review D-0018** (the activity log, proposed) when the user chooses. Points to raise: 3 years before entries are deleted (1 is the minimum); prints logged but not screens viewed; a renamed row showing its new name in older entries; the clinic's log doctor-only; calling and skipping tokens and admin-panel edits not logged; the device code telling devices apart but not people.

**Review D-0019** (settings screens, proposed) when the user chooses. Points to raise: staff logins still in the admin panel; reordering rules puts live ones back to draft; prices doctor-only.

**Review D-0020** (hosting, proposed) before the first `terraform apply`. Points to raise: one server and a single-zone database; the domain; a staging copy first or not. Nothing has been created on AWS: the user applies it ([deployment](deployment.md)).

**Carried into later slices** (the user's ideas from 2026-10-30, discussed in that slice's session):
- *Settled in slice 5 (D-0014):* how long a visit lasts (one visit per stay that day, reopened the same day) and passing a patient or a section to someone (the Tasks screen). Late changes on an earlier day's visit, other than test results, still have no addendum.
- *Settled in slice 7 (D-0016):* one device editing a section at a time, asking for a section, live hand-offs, and "go to the nurse" on the status page. A section passed to someone (D-0014) could also hand over editing it; that isn't built.
- *Settled in slice 9 (D-0018):* a visit's history. Who wrote in which section is gathered into the finish (and a later finish after reopening), not logged at every autosave, and a deletion is logged without the deleted content (D-0011).

## Pre-release checklist

These must be done before real patient data is stored.

**Data protection (DPDP Act 2023 and Rules 2025)**
The main duties apply from about May 2027. A proposal to start them earlier had not been confirmed as of Oct 2026. ([Rules, PIB](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf))
- [ ] A consent notice on the patient form, in Hindi and English
- [ ] Encryption in transit and at rest; access control by role
- [ ] An activity log kept for at least one year. Built in slice 9 ([D-0018](decisions/0018-activity-log.md)): entries kept 3 years; done once the production table exists (below)
- [ ] A breach-response process: report within 72 hours
- [ ] A way to handle requests to see, correct or erase a patient's data
- [ ] A published contact point for data questions
- [ ] A written agreement between the clinic (data fiduciary) and whoever hosts OPDly (data processor)
- [ ] If an external extraction service gets real data: patient notice and the provider's data terms ([D-0004](decisions/0004-automatic-assistance-scope.md))
- [ ] Per-person accountability on shared devices ([D-0003](decisions/0003-login-v1.md)). The activity log names the device each action came from, not the person using a shared one (D-0018)

**Prescriptions**
- [ ] The doctor's registration number on prescriptions and receipts (IMC Regulations 2002, 1.4.1). Printed once the doctor fills it in on the Settings screen (D-0015)
- [ ] Drugs written by generic name, legibly (IMC Regulations 2002, 1.5). Prints show the generic names of medicines picked from the list (D-0015); medicines typed by hand print as typed
- [ ] A maintained source for the banned fixed-dose combination list (156 combinations banned in Aug 2024), if the warning is turned on

**Before offering OPDly to any other clinic**
- [ ] Recheck CDSCO guidance on medical-device software. Dose suggestions may count as clinical decision support.

**First deployment** (each is written in `infra/` and `deploy/`, [D-0020](decisions/0020-hosting.md); ticked once `terraform apply` has made it and a deploy has run)
- [ ] Hosting that holds connections open for live updates, without buffering, with an idle timeout over 20 seconds, and over HTTP/2 ([D-0016](decisions/0016-live-updates.md)). Caddy on the server, `flush_interval -1`, HTTP/2 and HTTP/3
- [ ] The scans bucket: private, encrypted at rest, CORS letting the web app's address PUT and GET, and uploads that were never confirmed deleted ([D-0017](decisions/0017-scans-and-extraction.md)). By the server's hourly `clean_pending_scans`, since an S3 rule can't tell which uploads reached a record
- [ ] The extraction queue, somewhere to run the extraction service (with Tesseract), and its shared token kept as a secret. In the server's Docker Compose, the token in SSM Parameter Store
- [ ] The activity log's DynamoDB table: time to live on `keep_until`, point-in-time recovery and deletion protection on, and the backend's role allowed only to add items and query them ([D-0018](decisions/0018-activity-log.md))
- [ ] The domain's DNS pointing at the server, and the first clinic made with `setup_clinic`
- [ ] A restore of the database tried once from its backups, before real data goes in

## Later

- **Lab module:** a lab work list, results sent directly to the record
- **Hindi on prints:** an option to print or show the patient's copy with Hindi labels (the user, 2026-11-09: "may be next phase")
- **Basic offline mode** for when the internet drops
- **ABDM integration:** ABHA, Scan and Share, sharing records
- **Per-person login on shared devices** (PIN or passkeys)
- **Staff logins on the Settings screen** (adding a nurse, resetting a password), so the doctor never needs the admin panel ([D-0019](decisions/0019-settings-screens.md))
- **Error tracking and browser tests:** Sentry and Playwright, from [D-0006](decisions/0006-tech-stack.md), not built yet
- **A staging copy** of the hosting, and a second server behind a load balancer if downtime during deploys matters ([D-0020](decisions/0020-hosting.md))
- **App icons as PNGs** for installing on phones that don't accept the SVG one
- **Paid notifications** (SMS or WhatsApp), if the clinic wants them
- **Larger setups:** departments, separate nursing stations ([D-0005](decisions/0005-multi-clinic-data-model.md))
- Candidates from the [ideas backlog](ideas.md)
