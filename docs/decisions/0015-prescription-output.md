# D-0015: Printed prescriptions and receipts

- **Date:** 2026-11-08
- **Status:** proposed. Built in prototype slice 6 for the user to review.

## In short
- A visit prints as an A4 PDF made by the backend: opened in the browser to print, or downloaded when no printer is connected.
- There are two versions of a visit. The **patient's copy** leaves out what the clinic keeps to itself. The **full record**, for the clinic, has everything.
- A clinic setting chooses what the patient's copy shows, part by part. By default it leaves out the analysis and notes and the family history.
- On finishing, the doctor says whether the patient gets a copy, and which earlier visits go with it. Sent home, the copy is printed straight away. Sent to the nurses, they print it from the Tasks screen.
- Each doctor fills in their name as printed, qualifications and registration number. Whether the number is printed is the doctor's choice; it is printed by default.
- A receipt can be printed with the prescription or on its own, by staff who see the cost.

## Context
Requirements §8 asks for a copy for the patient (the doctor chooses whether the patient gets one, optionally with older records), A4 print or a PDF download, some fields hidden from the patient's copy (which ones was still open), and the doctor's registration number on prescriptions and receipts. Requirements §2 asks for the patient ID on prescriptions, also as a QR code. [D-0006](0006-tech-stack.md) chose WeasyPrint for one A4 layout for print and download.

## Decision

### One PDF, printed or downloaded
- The backend makes the PDF from an HTML page with WeasyPrint. "Open to print" opens it in a new tab, where the browser's PDF viewer prints it. "Download PDF" saves it.
- Anyone on staff can print any visit, in any state. A visit not finished yet says so at the top of the page.
- The page fetches nothing from outside: the QR code is part of the page. Text typed into a visit is printed as text.
- The PDF isn't stored. It is made again each time from the record.

### The patient's copy and the full record
- The patient's copy shows the parts the clinic chooses. Each part is a switch on the Settings screen: visit details, patient fields, special conditions, family history, symptoms, analysis and notes, medicines, precautions, procedures, tests, test results, and the note under each section.
- By default every part is shown except **analysis and notes** and **family history**. Analysis and notes is where the doctor writes for the clinic; family history is about relatives.
- A clinic-defined field can also be left off the patient's copy on its own (for example a "referred by" field).
- The patient's copy has the special conditions ongoing on the visit's date. The full record also has those that ended that day, and the values of fields the clinic has since removed.
- The bill is never part of the prescription. It prints as a receipt.

### Earlier visits
- A print can add the last visit, the last 3, or every earlier visit, newest first, on a new page. Only finished visits from before the printed one are added, with the same parts left out.

### The doctor's choice on finishing
- The finish dialog asks for the patient's copy: no copy, this visit, or this visit with the last, the last 3 or every earlier visit. Each device remembers the last choice.
- Sent straight to the patient with a copy, the print dialog opens on the finished visit.
- Sent to the nurses, the choice shows on their Tasks screen with a "Print patient's copy" button.
- The visit keeps the choice. Reopening clears it, so finishing again asks again.

### The letterhead and the doctor's details
- The top of each page has the clinic's name, up to four lines the clinic sets (address, phone, OPD hours), and the doctor who finished the visit: the name as printed, qualifications and registration number. The end has a signature line and the clinic's footer text.
- Each doctor fills in their own details on the Settings screen. An empty name prints "Dr." and the doctor's name.
- The registration number is printed by default, because the law asks for it (IMC Regulations 2002, 1.4.1). A doctor can turn it off.
- Medicines picked from the clinic's list also show their generic names and strengths, when the name doesn't already say them (IMC Regulations 2002, 1.5).
- The patient block has the name, age on the visit's date, gender, patient ID, place and date, and a QR code that holds only the patient ID.

### The receipt
- Staff who see the cost ([D-0014](0014-billing-and-handoff.md)) can add the receipt on its own page, or print only the receipt. It lists the bill's lines, an adjustment when the total was changed, the total, and whether it is paid.

## Consequences
- Pango, which WeasyPrint draws with, is a new system library. Locally it comes from `./env` ([D-0007](0007-local-dev-environment.md)); the server image will need it too.
- A phone browser without a built-in PDF viewer (Android Chrome) downloads the PDF and opens it in a PDF app, which prints or shares it.
- Labels on the print are in English. The doctor's own text prints in whatever language it was typed, Hindi included.
- The activity log (roadmap slice 9) could record who printed what. Printing changes nothing in the record now.

## Alternatives considered
- **The browser's own print of the visit screen:** no work on the backend, but each browser lays the page out differently, and a PDF couldn't be downloaded or, later, sent.
- **Hiding a fixed list of fields:** simpler, but clinics differ on whether the diagnosis goes on the patient's copy. The clinic decides ([D-0001](0001-clinic-configurable-core.md)).
- **Storing each PDF:** a copy of what was handed over, but it would go stale when a visit is reopened. A record of who printed what belongs in the activity log.
- **Opening the PDF straight after finishing in one click:** a tab opened after the server answers is often stopped by the browser as a pop-up, so the print dialog opens on the finished visit instead.
- **A QR code with a link to the record:** a link on paper that gets lost could be followed. The patient ID alone is enough to find the record at the clinic.

## Open points for review
- What the patient's copy shows by default: everything except analysis and notes and family history. The note under each section is shown.
- The registration number is printed unless the doctor turns it off.
- Labels in Hindi: wanted later, perhaps in the next phase (the user, 2026-11-09).
