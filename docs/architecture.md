# Architecture

How the parts of OPDly fit together. The choices and the reasons behind them are in [D-0006](decisions/0006-tech-stack.md). The data model principles are in [D-0005](decisions/0005-multi-clinic-data-model.md).

```mermaid
flowchart LR
  subgraph Clients
    P[Patient phone<br/>browser via QR]
    N[Nurse phone<br/>installed web app]
    D[Doctor laptop/tablet<br/>installed web app]
  end
  CF[Caddy<br/>HTTPS, web app, proxy]
  API[Django + Ninja<br/>main backend]
  PG[(PostgreSQL<br/>clinical data)]
  R[(Redis<br/>live state)]
  DDB[(DynamoDB<br/>activity log)]
  S3[(S3<br/>scans, PDFs)]
  Q[[SQS<br/>jobs]]
  X[FastAPI<br/>extraction service]

  P & N & D -->|HTTPS| CF
  CF -->|REST + live events| API
  P & D -->|upload with a signed link| S3
  API --> PG
  API --> R
  API --> DDB
  API -->|"read this scan"| Q
  Q --> X
  X -->|reads the file| S3
  X -->|suggested fields| API
```

## Components
- **Caddy:** the front door on the server. It holds the HTTPS certificate, serves the web app's files, and passes the API and the admin panel to the backend without buffering, so the browser sees one origin ([D-0020](decisions/0020-hosting.md)). In development the Vite server does this job.
- **Web app:** React + TypeScript, served as static files and installable as an app. One codebase covers all three roles. Screens are shown according to the user's role. The doctor changes the clinic's settings, lists and rules on its Settings and Medicines screens ([D-0019](decisions/0019-settings-screens.md)).
- **Main backend (Django + Ninja):** the REST API, login and roles, the admin panel for staff logins, prescription PDFs (WeasyPrint), and live queue events (server-sent events).
  - **Login:** Django sessions in a cookie, with a CSRF token on every write. Sessions last 90 days from last use ([D-0003](decisions/0003-login-v1.md)). "Log out other devices" ends every other session of that user.
  - **Server:** Uvicorn, an ASGI server, because a stream stays open for minutes.
  - **Live updates:** each write publishes a short event through Redis when it commits. Open screens hear it on a stream and refetch through the API, so an event carries no patient data. Screens also check every 60 seconds for what no event announces, and as often as they used to (every 5 to 10 seconds) when they have no stream ([D-0016](decisions/0016-live-updates.md)).
- **Extraction service (FastAPI):** takes jobs from SQS, asks the main backend what to read (text, or a short-lived link to a scan in S3), runs the configured provider, and sends suggested fields back. The backend checks every answer's shape. Suggestions stay unverified until the doctor confirms them. The first provider reads by pattern, with Tesseract for photos; a local model or an external service can be added behind the same interface ([D-0017](decisions/0017-scans-and-extraction.md)).
- **PostgreSQL:** all patient and clinic data, including clinic-defined fields and clinic settings (JSON columns). Every row carries a clinic ID. Name matching uses the `pg_trgm` extension.
- **S3:** scans, uploaded and viewed by the browser through links the backend signs for a few minutes. The bucket itself is private.
- **SQS:** jobs for the extraction service. A message is a job's ID only, so no patient data waits in the queue.
- **Redis:** events for live updates, who is editing which section of a visit, rate limits on the public QR form, caching. Nothing in it is the only copy of anything, and the app keeps working without it, more slowly.
- **DynamoDB:** the append-only activity log. The backend can add entries but cannot change or delete them, and DynamoDB deletes each after 3 years. An entry is saved in PostgreSQL with the change it describes and sent to DynamoDB once that commits, so none is lost while DynamoDB is away. Entries hold no clinical content ([D-0018](decisions/0018-activity-log.md)).

## Main flows
1. **Joining the queue:** the patient scans the day's QR code and fills in the form. The backend checks the day's code, the opening hours and the rate limit, then creates a token in PostgreSQL and publishes a live update through Redis. Staff see possible earlier records and confirm the match ([D-0002](decisions/0002-patient-matching.md)).
2. **The visit:**
   - The doctor picks the next patient. Past records and the patient's history load.
   - The visit saves as the doctor types, refusing a save from an out-of-date copy ([D-0009](decisions/0009-visit-record-storage.md)). One device edits a section at a time, and others can ask for it ([D-0016](decisions/0016-live-updates.md)).
   - Orders are added, with doses filled in by the clinic's rules, worked out on the backend ([D-0012](decisions/0012-medicines-and-dose-rules.md)).
   - The cost is calculated from the clinic's prices, and the doctor can change and lock it ([D-0014](decisions/0014-billing-and-handoff.md)).
   - The visit is handed off to the nurse task list or straight to the patient. A doctor can reopen it the same day.
   - The meaningful steps are recorded in the activity log: starting, finishing with who wrote in which section, reopening, results, tasks and the bill, not each save ([D-0018](decisions/0018-activity-log.md)).
3. **Scan import:**
   - The scan uploads to S3 through a signed link, and the backend checks it arrived before putting it on the patient's record.
   - The backend queues a job, and the extraction service returns suggested fields.
   - A doctor confirms, corrects or rejects each field. The scan stays attached and marked external ([D-0017](decisions/0017-scans-and-extraction.md)).
4. **Fill from text:** the doctor's dictated or typed text goes to the extraction service the same way. Its suggestions come back to the visit screen, which adds the ones the doctor chooses.
5. **Prescription output:** the backend renders an A4 PDF to print or download, leaving out of the patient's copy what the clinic chooses ([D-0015](decisions/0015-prescription-output.md)). It isn't stored.
6. **Activity log:** an endpoint that changes something adds an entry to an outbox table in the same transaction. After the commit, the backend sends waiting entries to DynamoDB with a write that never overwrites. The visit screen and the doctor's Activity screen read DynamoDB and the outbox together ([D-0018](decisions/0018-activity-log.md)).

## Environments
- **Local:** native processes from the contained `./env` folder: PostgreSQL, Redis, the backend and the extraction service, with moto standing in for S3, SQS and DynamoDB ([D-0007](decisions/0007-local-dev-environment.md), [development](development.md)).
- **CI:** GitHub Actions runs the linters, the migrations and deployment checks, pytest against PostgreSQL and Redis, the web app's type check and build, `terraform validate`, and builds the three images (`.github/workflows/ci.yml`). Browser tests (Playwright) aren't written yet.
- **Cloud:** AWS Mumbai (ap-south-1), defined in Terraform (`infra/`): one EC2 server running Caddy, the backend, the extraction service and Redis in Docker; RDS PostgreSQL; and S3, SQS and DynamoDB. Settings and secrets are in SSM Parameter Store, logs in CloudWatch. A deploy is started by hand in GitHub Actions and runs on the server through SSM ([D-0020](decisions/0020-hosting.md), [deployment](deployment.md)).
