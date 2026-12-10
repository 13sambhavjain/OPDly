# D-0019: Settings screens

- **Date:** 2026-12-06
- **Status:** proposed. Built in prototype slice 10 for the user to review.

## In short
- Everything a clinic decides ([D-0001](0001-clinic-configurable-core.md)) is now changed in the app by a doctor, not in the admin panel: OPD hours and the queue, the clinic's fields, its lists, the sample patients, medicines and their dose rules, and the test and procedure lists with their prices.
- Each part is saved as a whole and checked before anything is saved. A change that would break something already in use is refused with the reason, rather than saved and left broken.
- Staff logins and the clinic itself stay in the admin panel, and the first clinic is made with a command on the server.

## Context
[D-0001](0001-clinic-configurable-core.md) promised that the doctor edits fields, lists and rules "in the app's settings, with no code change". Until slice 10 only permissions ([D-0010](0010-more-clinic-permissions.md)), billing ([D-0014](0014-billing-and-handoff.md)), printing ([D-0015](0015-prescription-output.md)) and automatic help ([D-0017](0017-scans-and-extraction.md)) were on the Settings screen. Medicines, dose rules, tests, procedures, fields and lists were kept in the admin panel, which a doctor can't be expected to use, and which logs nothing to the activity log ([D-0018](0018-activity-log.md)).

## Decision

### Where each setting lives
- **Settings screen**, in tabs: *Clinic* (who may do what, billing, printing, automatic help, the doctor's details on prints), *Queue* (OPD hours by day, when token numbers restart, walk-ins only in OPD hours, the patient's status page, whether the QR form asks for a phone number), *Fields* (visit fields and patient fields), *Lists* (special conditions with their own fields, symptoms, family history conditions), *Tests and procedures* (with prices), *Medicines* (the banned-combination warning, and the sample patients).
- **Medicines screen:** adding and changing a medicine (generic names and strengths, usual instructions, strength for per-kg doses, price, in use or not), and its dose rules: add, change, delete, move up or down, try, make live.
- Everyone on staff sees the settings. Only a doctor changes them, as before.
- **Not in the app:** staff logins and the clinic itself (name, join link, patient ID prefix). The clinic is made once with `setup_clinic`; nurses' logins are added in the admin panel. In-app staff logins are a later item.

### Checks before saving
- **A field keeps its type.** Values are stored under a field's key ([D-0009](0009-visit-record-storage.md)), so changing a number field to text would leave old values that no longer fit. To change a field's meaning, add a new field and remove the old one. A removed field's values stay where they are. A new field's key is made from its name and never changes after it is saved.
- **A special condition a patient still has stays on the list.** Its label and highlight (an allergy in red) would otherwise disappear from that patient's record. The doctor ends it on their records first. A condition a sample patient has stays too.
- **A change that would stop a live dose rule working is refused**, naming the rules and why, e.g. removing the weight field while a per-kg rule is live. The doctor puts those rules back to draft first. Draft rules are left alone: they already show what is wrong with them.
- **Dose rules go back to draft when what they do changes** ([D-0012](0012-medicines-and-dose-rules.md)): a rule whose conditions or dose change, a rule moved up or down (the first rule that fits decides, so order is part of what a rule does), and a medicine's live per-kg rules when its strength (mg per dose unit, or rounding) changes. A rule sent back unchanged stays live.
- **A medicine, test or procedure is turned off, not deleted**, so old visits keep it. Dose rules can be deleted; visits keep the doses they were given.
- **Names are unique** in each list, whatever the case.
- **Prices:** a finished visit's bill keeps the prices it was given ([D-0014](0014-billing-and-handoff.md)); a new price applies to visits not yet finished.

### Activity log
Every change is logged ([D-0018](0018-activity-log.md)): settings parts with what changed (a list is noted as changed, without its contents), medicines added or changed (name, price, in use, usual dose, strength), dose rules added, changed, deleted or reordered, and whether live rules went back to draft, tests and procedures added or changed with their price.

## Consequences
- The admin panel is now only for staff logins and for the developer.
- Saving a part stores it whole in the clinic's settings, so a later change to OPDly's defaults no longer reaches a part the clinic has saved. That is what a clinic that changed a list expects.
- A doctor who wants to remove a field a live rule uses has two steps instead of one. The refusal says which.

## Alternatives considered
- **Leave lists in the admin panel:** fails D-0001, and admin edits aren't in the activity log.
- **Save and show what broke:** a live dose rule silently stops applying, and a doctor may not look. Refusing is safer.
- **Let a field change type and convert old values:** conversions such as text to number lose data or guess. A new field is clearer.
- **Delete medicines, tests and procedures:** old visits and bills would point at nothing.

## Open points for the review
- Staff logins in the app (adding a nurse, resetting a password, turning a login off), so the doctor doesn't need the admin panel at all.
- Whether reordering rules should put live rules back to draft, or only warn.
- Whether a nurse should be able to change prices (now doctor-only, like all settings).
