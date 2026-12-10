# OPDly

Clinic management for small clinics:
- a patient queue that patients join by scanning a QR code
- a visit screen that loads a returning patient's history
- medicines with dose rules the doctor sets
- task lists for nurses, automatic billing, and printable prescriptions

OPDly runs in the browser and can be installed as an app.

**Status:** the prototype is built: all ten slices work end to end, with made-up data, and the code to host it on AWS is written but not yet applied. Real patient data waits for the [pre-release checklist](docs/roadmap.md#pre-release-checklist). The slices:
- staff login, patients joining the queue by QR code in Hindi or English, walk-ins, checking returning patients against earlier records, and the doctor's queue
- the visit screen: the patient's special conditions (such as pregnancy weeks and due date), family history, past visits showing the history as it stood on their date, the clinic's own fields with their units (temperature in °C or °F), and the six sections of a visit, saved as the doctor types
- correcting a patient's details, and a Settings screen where the doctor chooses who may do what
- the clinic's medicine list with dose rules: picking a medicine fills in its dose (for example per kg of weight), rules are tried on sample patients before a doctor makes them live, and banned combinations are flagged
- prescription sets suggested by the visit's symptoms, repeating the last prescription, the clinic's test list, and test results typed in even after the visit is finished
- the bill worked out from the prices of medicines, procedures and tests, which the doctor can change and lock; finishing a visit sends the patient to the nurses or straight home; and a Tasks screen where nurses tick off what they give, do and explain
- A4 prescriptions and receipts as PDFs: the patient's copy leaves out what the clinic keeps to itself, and carries the doctor's registration number and the patient ID as a QR code
- live updates: every screen changes within a moment of a change elsewhere; one device edits a section of a visit at a time, and others can ask for it; and the patient's phone says when to go to the nurse
- scans of old prescriptions and reports on the patient's record, read automatically into suggestions a doctor checks, and "fill from text", which turns dictated notes into suggested symptoms, medicines and tests; both come from a separate extraction service
- an activity log of who did what, which the app can't change: a visit's history, finished and amended visits saying who wrote where, and the doctor's view of the clinic's day, with each action's device
- Settings screens where the doctor changes OPD hours, the clinic's fields and lists, the sample patients, medicines and their dose rules, and the tests and procedures with their prices; a change that would break a live dose rule or a patient's record is refused with the reason

To run it locally, see [development](docs/development.md); to host it, [deployment](docs/deployment.md). What comes next is in the [roadmap](docs/roadmap.md).

**First user:** a single-doctor clinic with a few nurses. The data model also leaves room for larger setups, such as several departments or a hospital, without a rewrite.

## Documentation

| Document | What it holds |
|---|---|
| [Requirements](docs/requirements.md) | What version 1 does |
| [Architecture](docs/architecture.md) | How the parts fit together |
| [Development](docs/development.md) | Setting up the local environment |
| [Deployment](docs/deployment.md) | Putting OPDly on AWS and running it |
| [Design decisions](docs/decisions/README.md) | Decisions, the reasons for them, and the alternatives considered |
| [Roadmap](docs/roadmap.md) | Phases, and the checklist that must be done before real patient data goes in |
| [Ideas](docs/ideas.md) | Features under consideration, not yet planned |
| [Changelog](CHANGELOG.md) | Notable changes |

## Tech stack

- **Web app:** React + TypeScript, installable as an app
- **Backend:** Django + Django Ninja (REST), with a separate FastAPI service for document extraction
- **Data:** PostgreSQL, Redis, Amazon DynamoDB
- **Infrastructure:** S3, SQS, Docker, GitHub Actions and Terraform on AWS, with Caddy in front of one server and RDS for PostgreSQL

The reasons for each choice are in [D-0006](docs/decisions/0006-tech-stack.md).
