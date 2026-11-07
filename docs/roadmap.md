# Roadmap

## Phases

| Phase | Goal | Status |
|---|---|---|
| 0. Design | Requirements, design decisions, tech stack | done |
| 1. Prototype | Version 1 [requirements](requirements.md) working end to end, with made-up data | in progress |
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
| 5. Billing and hand-off | Cost, lock, cash collected, nurse task list (§6, §7). Also passing a patient or a section to someone (below) | — |
| 6. Prescription output | A4 PDF (§8) | — |
| 7. Live updates | Server-sent events through Redis in place of polling (§1). Also asking for a section someone else is editing (below) | — |
| 8. Scan import and fill from text | S3, SQS and the extraction service (§9, §10) | — |
| 9. Activity log | DynamoDB (architecture), including a visit's history at meaningful points (below) | — |
| 10. Settings screens | The doctor edits lists, fields and switches in the app instead of the admin panel (D-0001), including medicines, dose rules and sample patients (D-0012) and the test list (D-0013). Permissions are already on the Settings screen (D-0010) | — |

**Before the clinic trial: review D-0012** (dose rules, proposed; the user postponed the review on 2026-11-07). The open point: when no rule fits, the usual dose applies, so a gap between rules (weight 10–20 kg and 20–40 kg, nothing for a 7 kg baby) falls through to the usual dose. Options: warnings collect while doses decide, and a medicine with dose rules gets no dose when none fits (recommended); back to "no rule fits, no dose"; or keep it.

**Carried into later slices** (the user's ideas from 2026-10-30, discussed in that slice's session):
- **How long a visit lasts (slice 5).** One visit could cover the patient's whole stay in the OPD that day, for example going for a test and coming back with the result. A "New visit" button would start a separate one. Test results no longer depend on it: they are typed in on the test at any time (D-0013). Whether other late changes need reopening or an addendum is still open.
- **Passing a patient or a section to someone (slice 5).** A doctor or nurse sends a patient, or one section, to another staff member for attention, with a notification. This builds on the nurse task list.
- **One device edits a section at a time (slice 7).** The screen shows who is editing which section. Someone else can ask for it, and it passes over when the editor agrees or stops typing. Until then, two devices editing different sections are merged (D-0009).
- **A visit's history (slice 9).** Record who changed what at meaningful points (finish, reopen, amend) rather than on every autosave. A deletion is logged without the deleted content, so the entry is really gone (D-0011).

## Pre-release checklist

These must be done before real patient data is stored.

**Data protection (DPDP Act 2023 and Rules 2025)**
The main duties apply from about May 2027. A proposal to start them earlier had not been confirmed as of Oct 2026. ([Rules, PIB](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf))
- [ ] A consent notice on the patient form, in Hindi and English
- [ ] Encryption in transit and at rest; access control by role
- [ ] An activity log kept for at least one year
- [ ] A breach-response process: report within 72 hours
- [ ] A way to handle requests to see, correct or erase a patient's data
- [ ] A published contact point for data questions
- [ ] A written agreement between the clinic (data fiduciary) and whoever hosts OPDly (data processor)
- [ ] If an external extraction service gets real data: patient notice and the provider's data terms ([D-0004](decisions/0004-automatic-assistance-scope.md))
- [ ] Per-person accountability on shared devices ([D-0003](decisions/0003-login-v1.md))

**Prescriptions**
- [ ] The doctor's registration number on prescriptions and receipts (IMC Regulations 2002, 1.4.1)
- [ ] Drugs written by generic name, legibly (IMC Regulations 2002, 1.5)
- [ ] A maintained source for the banned fixed-dose combination list (156 combinations banned in Aug 2024), if the warning is turned on

**Before offering OPDly to any other clinic**
- [ ] Recheck CDSCO guidance on medical-device software. Dose suggestions may count as clinical decision support.

## Later

- **Lab module:** a lab work list, results sent directly to the record
- **Basic offline mode** for when the internet drops
- **ABDM integration:** ABHA, Scan and Share, sharing records
- **Per-person login on shared devices** (PIN or passkeys)
- **Paid notifications** (SMS or WhatsApp), if the clinic wants them
- **Larger setups:** departments, separate nursing stations ([D-0005](decisions/0005-multi-clinic-data-model.md))
- Candidates from the [ideas backlog](ideas.md)
