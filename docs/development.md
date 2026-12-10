# Development

Everything for local development lives in `./env`. Nothing is installed system-wide. The reasons are in [D-0007](decisions/0007-local-dev-environment.md).

## Requirements
macOS or Linux (on Windows, use WSL), `git`, `curl` and a POSIX shell.

## First-time setup
```sh
sh scripts/bootstrap-env.sh
```
This downloads micromamba and installs Node.js 24, PostgreSQL 17, Redis, uv, Pango (which draws the prescription PDFs), Tesseract (which reads the text in photographed scans) and Python 3.14.7 into `./env`. It then creates the local database (role and database `opdly`) and starts PostgreSQL and Redis. It is safe to re-run.

Then copy the local settings, and install the Python and web dependencies:
```sh
cp .env.example .env
source scripts/env.sh
uv sync
(cd web && npm install)
(cd backend && python manage.py migrate)
```
`uv sync` also installs moto, which stands in for S3, SQS and DynamoDB, and the extraction service's packages. A `.env` made before the scans slice needs the S3 and SQS lines from `.env.example`; without them, scans and fill from text are switched off and everything else works. One made before the activity log needs its `ACTIVITY_TABLE` line; without it, log entries stay in PostgreSQL and the screens still show them. If moto was already running when you added it, `cd backend && python manage.py cloud_setup` makes the table.

## In every new terminal
```sh
source scripts/env.sh
```
This puts the tools in `./env` first on your `PATH` and keeps all caches inside `./env`. On macOS it also points `DYLD_FALLBACK_LIBRARY_PATH` at `./env`, where WeasyPrint finds Pango. On Linux, WeasyPrint uses the system's Pango instead (for example `apt install libpango-1.0-0`); this hasn't been tried yet.

## Local services
```sh
sh scripts/services.sh start    # PostgreSQL on localhost:5432, Redis on localhost:6379, moto on localhost:4566
sh scripts/services.sh status
sh scripts/services.sh stop
```
- **PostgreSQL:** data is kept in `env/data/postgres`.
- **Redis:** nothing is saved to disk, because it only holds short-lived state.
- **moto** stands in for S3, SQS and DynamoDB ([D-0007](decisions/0007-local-dev-environment.md)). `start` also makes the bucket for scans, the queue for the extraction service and the activity log's table (`python manage.py cloud_setup`). moto keeps everything in memory: stopping it loses the scans uploaded to it, while their rows stay in PostgreSQL and show a broken file, and the log entries sent to it.
- **The activity log** sends its entries to moto as each change is saved. While moto is stopped they wait in PostgreSQL, marked "Not in the log yet" on screen, and go with the next change once it is back. `python manage.py send_activity` sends them straight away ([D-0018](decisions/0018-activity-log.md)).

## Running the app
Three processes, each in its own terminal (after `source scripts/env.sh`):
```sh
cd backend && uvicorn config.asgi:application --reload --timeout-graceful-shutdown 2   # API and admin on localhost:8000
cd web && npm run dev                                                                   # web app on localhost:5173
cd extraction && uvicorn opdly_extraction.main:app --reload --port 8100                 # reads scans and text
```
Open http://localhost:5173. The web dev server forwards `/api`, `/admin` and `/static` to the backend, so the browser sees one origin and the session and CSRF cookies work as they will in production. It also forwards `/s3` to moto, where the browser uploads and views scans.

The extraction service takes its jobs from the queue, so it can start before or after the backend, and the app works without it: a scan is saved, and its reading waits on the queue until the service runs, or is given up after 3 minutes. http://localhost:8100/health says whether it is taking jobs and whether it can read photos ([D-0017](decisions/0017-scans-and-extraction.md)).

The backend needs an ASGI server for its live updates ([D-0016](decisions/0016-live-updates.md)). `--timeout-graceful-shutdown` stops a reload from waiting for open streams to end. `python manage.py runserver` still works, but screens then fall back to checking every few seconds.

To run a second pair beside the first, give each its own port:
```sh
cd backend && uvicorn config.asgi:application --reload --timeout-graceful-shutdown 2 --port 8001
cd web && OPDLY_WEB_PORT=5174 OPDLY_BACKEND=http://localhost:8001 npm run dev
```
The web dev server stops with an error when its port is taken, rather than moving to another one.

To try two people on one computer, log in at `localhost:5173` in one tab and at `127.0.0.1:5173` in another: they are different sites to the browser, so they keep separate logins. The web dev server has to be listening on that address (`npm run dev -- --host 127.0.0.1`). A tab in the background closes its stream, so keep the windows side by side.

### On a phone
A phone on the same Wi-Fi can't open `localhost`, and the waiting-room screen's QR code points at whatever address the screen was opened on. So run a pair that the Wi-Fi can reach, beside the usual one (macOS; on Linux, use the computer's address from `hostname -I`):
```sh
cd backend && DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,$(ipconfig getifaddr en0) uvicorn config.asgi:application --reload --timeout-graceful-shutdown 2 --port 8001
cd web && OPDLY_WEB_PORT=5174 OPDLY_BACKEND=http://localhost:8001 npm run dev -- --host 0.0.0.0
```
Then open `http://<the computer's address>:5174/display` on the computer, log in, and scan its QR code with the phone. Both pairs share the database and Redis, so a patient who joins on the phone shows up live on a queue open at `localhost:5173`.
- The web dev server then answers anyone on the Wi-Fi, and the backend runs with `DJANGO_DEBUG=true`. Use it with demo data only, on a network you trust, and stop it afterwards.
- The page is plain `http://`, so the browser treats it as not secure: features such as `crypto.randomUUID` are missing there (`web/src/lib/random.ts` covers that one).
- If the phone can't load the page, check that it's on the same Wi-Fi (not mobile data or a guest network) and that the Mac's firewall allows Node.

## Demo data
```sh
cd backend && python manage.py seed_demo           # first time
cd backend && python manage.py seed_demo --reset   # start again
```
This creates "Demo Clinic" with 30 made-up patients, past visits and five tokens in today's queue. Token 2 has special conditions and family history; token 3 is about 14 weeks pregnant, and her past visit shows her at 6 weeks. Token 5 was seen already and sent to the nurses, so the Tasks screen has a patient with one task ticked and the cash still to collect. Some old visits have a temperature recorded in °F. The command prints the demo logins (a doctor, a nurse, a shared nurse device, and an admin for `/admin`). Its OPD hours run 07:00–23:00 every day so the QR form is open whenever you try it. The patient form is at `/join/demo`, and the waiting-room screen is at `/display`.

The demo clinic also gets the starter lists: medicines (with usual instructions on a few, example dose rules on the paracetamol and ibuprofen syrups and on amoxicillin, and made-up prices on a few), tests and procedures (made-up prices on a few) and prescription sets. Its consultation fee is a made-up ₹200. It has a made-up letterhead for prints, and the demo doctor has made-up qualifications and a registration number; token 5's doctor asked for a printed copy, so the Tasks screen offers to print it. The rules are examples only, not checked doses. Token 3's past visit has a typed CBC result. To add the starter lists to another clinic:
```sh
cd backend && python manage.py load_starter_lists <clinic-slug>
```

`seed_demo` runs only with `DJANGO_DEBUG=true`: its logins share a password written in the code, and one is a superuser. A real clinic is made with `setup_clinic` ([deployment](deployment.md)).

Never load real patient data into a development database.

## Tests and checks
```sh
cd backend && pytest        # backend tests, against a throwaway PostgreSQL database and the local Redis
cd extraction && pytest     # the extraction service's tests
ruff check backend extraction && ruff format --check backend extraction
cd web && npm run build     # type check and production build
cd web && npm run lint
```
CI runs these on every push, and also Django's deployment checks, `terraform validate` and the image builds, which need Docker and Terraform and so aren't part of local development ([D-0007](decisions/0007-local-dev-environment.md)).
The backend tests call the API over HTTP, the way the web app does, rather than calling functions inside a module. A module can be rewritten from scratch and checked against the same tests. The tests in `backend/live` use the real Redis, each under a prefix of its own, so a running development server doesn't disturb them. Tests that need S3, SQS or DynamoDB use moto inside the test process (the `cloud` fixture), never the moto server, and play the extraction service through its endpoints. Without the `cloud` fixture, activity log entries stay in PostgreSQL, where the endpoints still read them; the `committed` fixture runs what waits for a request's commit, such as sending them.

## API types
The web app's request and response types are generated from the backend's OpenAPI schema. After changing an endpoint or schema in the backend, regenerate them:
```sh
cd web && npm run api:types
```
This writes `web/src/api/openapi.json` and `web/src/api/schema.d.ts`. Commit both. A type error in the web app after regenerating means the front end and the API disagree. The two event streams aren't in the schema; `web/src/lib/live.ts` has their types by hand.

## Code layout

| Path | Contents |
|---|---|
| `backend/config` | Django settings, URLs, and the API entry point (`api.py`) |
| `backend/clinics` | Clinic, place hierarchy, clinic settings and their defaults (`settings_schema.py`), the endpoints that change them, clinic-defined fields and lists (`fields.py` checks values), `setup_clinic` for a new server, the demo seed command, and `cloud_setup` for the local bucket, queue and table |
| `backend/accounts` | Staff logins, roles, who may call which endpoint |
| `backend/patients` | Patient records, patient IDs, search and match suggestions, special conditions, family history |
| `backend/queues` | Queues, the day's join code, tokens, the public form and status page |
| `backend/visits` | Visits, their sections, and orders (medicines, precautions, procedures, tests), with task ticks; finishing and reopening a visit |
| `backend/medicines` | The clinic's medicines, dose rules (`rules.py` checks and applies them), banned combinations, the optional starter list |
| `backend/catalogue` | The clinic's test and procedure lists with their prices, the optional starter lists |
| `backend/prescriptions` | Prescription sets, the optional starter sets |
| `backend/billing` | A visit's bill: its lines and total (`services.py` works them out), changing, locking and collecting it |
| `backend/handoffs` | Patients and sections passed to the nurses or one person, and the task list built from a visit's rows |
| `backend/printing` | Printed visits: what goes on the patient's copy, the full record and the receipt (`services.py`), the A4 page (`templates/printing`), and the PDF (`pdf.py`, WeasyPrint) |
| `backend/live` | Live updates: publishing events (`events.py`), the streams screens listen on (`streams.py`), and who is editing which section of a visit (`editing.py`) |
| `backend/scans` | Scans on a patient's record: the file in S3 (`storage.py`), what was read from each and its confirmation, and `clean_pending_scans` for abandoned uploads |
| `backend/assist` | Jobs for the extraction service: fill from text, reading a scan, the queue (`queue.py`), the shape every suggestion must have (`suggestions.py`), and the service's own endpoints |
| `backend/activity` | The activity log: adding an entry with each change (`log.py`), the outbox it waits in, the DynamoDB table (`store.py`), entries in words for the screens (`words.py`), and `send_activity` |
| `backend/config/aws.py` | The S3, SQS and DynamoDB clients, pointed at moto locally |
| `extraction/opdly_extraction` | The extraction service: the queue worker (`worker.py`), its health check (`main.py`), getting text out of a file (`reading.py`), the providers (`providers/`), and the pattern reader behind "rules" (`parsing.py`) |
| `web/src/pages` | One file per screen |
| `web/src/components` | Shared pieces; `components/visit` holds the visit screen's parts, `components/settings` the Settings screen's tabs, `components/medicines` the medicine and dose rule forms, `components/ui` the shadcn/ui components |
| `web/src/lib` | Login, queue and visit data (including saving as the doctor types), live updates and who is editing, bills, hand-offs and tasks, printing, scans and fill from text, the activity log, text in Hindi and English, formatting |
| `web/src/api` | The API client and the generated types |
| `Dockerfile` | The three server images: `backend`, `extraction`, and `web` (Caddy with the built web app) |
| `deploy` | What runs on the server: `compose.yaml`, the `Caddyfile`, `deploy.sh` and `housekeeping.sh` ([deployment](deployment.md)) |
| `infra` | Terraform for AWS ([D-0020](decisions/0020-hosting.md)) |
| `.github/workflows` | CI on every push, and the deploy, started by hand |

In each backend app, `models.py` holds the tables, `services.py` the rules, `schemas.py` the request and response shapes, `api.py` the endpoints, and `tests/` the tests. Small apps keep their shapes in `api.py`.

## What lives in `./env`

| Path | Contents |
|---|---|
| `env/bin` | micromamba, Python launchers |
| `env/tools` | Node.js, npm, PostgreSQL, Redis, uv, Pango, Tesseract |
| `env/python` | Python installations managed by uv |
| `env/venv` | The project virtualenv |
| `env/data` | Database files |
| `env/cache`, `env/mamba` | Package caches |
| `env/log`, `env/run` | Service logs, sockets and PID files |

## Removing everything
```sh
sh scripts/services.sh stop
rm -rf env
```
