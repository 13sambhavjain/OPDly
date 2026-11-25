# D-0017: Scans, fill from text and the extraction service

- **Date:** 2026-11-25
- **Status:** proposed. Built in prototype slice 8 for the user to review.

## In short
- A scan (a photo or PDF of an old prescription or report) is added to the patient's record and marked external. The browser sends the file straight to S3 by a link the backend signs; the bucket stays private.
- A scan can be attached to a test as its result.
- When the clinic has it on, a new scan is read automatically. What is read shows as suggestions marked "not checked" until a doctor confirms, corrects or rejects each one ([D-0004](0004-automatic-assistance-scope.md)). Nothing read from a scan is copied into a visit.
- **Fill from text:** the doctor types or dictates in a visit, and gets back suggestions for which part goes where. Each one is added only when the doctor chooses it, and stays editable.
- The **extraction service** is a separate FastAPI program that takes jobs from SQS. A message on the queue is a job's ID and nothing else: the service asks the backend what to read, and answers with suggestions, which the backend checks.
- The first provider reads by pattern, with Tesseract for photos. There is no model behind it, and nothing leaves the machine. It is the baseline other providers are measured against.
- Each kind of help can be switched off. Without a bucket or a queue, everything else works.

## Context
Requirements §9 and §10 ask for old records to be scanned in, with automatic reading as unverified suggestions, and for a "fill from text" box. [D-0004](0004-automatic-assistance-scope.md) limits all of it to suggestions the doctor confirms, with swappable providers. [D-0006](0006-tech-stack.md) chose S3, SQS and a FastAPI extraction service for this slice. [D-0007](0007-local-dev-environment.md) has moto stand in for AWS locally, and notes that this machine can't run a local vision model, so development uses made-up documents only.

## Decision

### Scans
- A photo (JPEG, PNG or WebP) or a PDF, up to 10 MB. On a phone, the file picker offers the camera.
- **Adding one** takes three steps, so a file never passes through the backend:
  1. The web app announces the file's type and size. The backend makes a pending scan and a link to upload that one file, signed for that type and size, which works for 5 minutes.
  2. The browser sends the file to S3 by the link.
  3. The web app says it is uploaded. The backend checks that a file of that size is in the bucket, and only then is the scan on the patient's record.
- The file's name in the bucket is `clinics/{clinic}/patients/{patient}/{random}.{ext}`. Neither the file's own name nor the patient's name is in it.
- **Viewing:** `/api/scans/{id}/file` checks the login and the clinic, then sends the browser on by a link that works for 5 minutes. Links are never stored.
- Each scan has a kind (prescription, test report or other), whom it is from, the date on the document, and the clinic's own note on it. Scans are listed by the document's date, newest first.
- **Who:** adding a scan and changing its details is a clinic permission, "Add scans", nurses by default ([D-0010](0010-more-clinic-permissions.md)). Everyone on staff sees them.
- **Deleting** removes the file and the scan for good, like a history entry made by mistake ([D-0011](0011-history-by-reference.md)). Whoever may add scans can delete one with nothing confirmed, such as one added to the wrong patient; once something on it is confirmed, only a doctor can.
- A scan belongs to the patient. Discarding the visit it was added in keeps it, and so does taking its test out of the visit.

### Reading a scan
- What is read becomes the scan's **fields**: each is a section with that section's values, and the piece of the document it was read from. The sections are the visit's six, plus the document's date and a test's result.
- They are **not checked** until a doctor confirms them. Correcting one confirms it as changed, and says so. Rejecting one deletes it. A confirmed date becomes the document's date.
- Confirming is a doctor's, always, not a clinic permission: it is the check [D-0004](0004-automatic-assistance-scope.md) asks for.
- Reading again replaces what nobody confirmed, and keeps what was confirmed without suggesting it twice.
- What a scan says stays on the scan. Nothing is copied into a visit or the patient's history.

### Fill from text
- A box at the top of the visit, for whoever may write in it, while it is in progress. The keyboard's own voice typing works in it (requirements §10).
- The text becomes a job, and the answer comes back as suggestions. **Nothing is written by the backend.** The web app adds what the doctor chooses, as if it were typed:
  - a medicine, test or procedure whose name is exactly on the clinic's list is linked to it; a medicine's dose then fills in from its rules as when picked, and a test or procedure brings its instructions
  - a row already in the visit under that name is left out
  - a note is added to "analysis and notes"
- Whatever the provider didn't recognise comes back as a note, so nothing said is lost.
- A suggestion for a section someone else is editing waits ([D-0016](0016-live-updates.md)).
- "Add all" adds every suggestion at once. The doctor has just said them, which is why it is offered here and not for a scan.

### The extraction service
- A separate program in `extraction/`. FastAPI serves only its health check; the work comes from the queue. So the service needs no address the backend can reach, and can sit on a machine behind the clinic's router.
- **A message is a job's ID.** The service asks `GET /api/assist/service/jobs/{id}` for what to read: the text, or a 5-minute link to the scan, and the names on the clinic's lists so it can spell what it reads the clinic's way. It gets no patient's name or ID. It answers `POST …/result`.
- The service proves itself with a shared token. Its endpoints take nothing else, and refuse everyone while no token is set.
- **The backend checks every answer** against a fixed shape: known sections, each section's own values, as text of a set length. Anything else refuses the whole answer. A provider can be replaced without trusting it.
- A message is deleted only once its job is answered. A fault in the service is tried again, up to three times, then the job is answered as failed. A document that can't be read is answered at once with the reason, which the screen shows.
- A job nobody answers in 3 minutes is marked failed, so every screen gets an end. A queue that can't be reached fails the job at once. A scan is saved whatever happens to its reading.
- Screens hear about answers through live updates ([D-0016](0016-live-updates.md)), and also check every few seconds while a job is open.
- **Providers** sit behind one interface ([D-0004](0004-automatic-assistance-scope.md)): text in, or a file in, suggestions out. The first, "rules":
  - finds names on the clinic's lists, durations, doses, how often and when, dates, test results and advice, in English and a few Hindi words as voice typing writes them
  - reads a PDF's own text, and a photo's through Tesseract (installed in `./env`); a PDF of pictures is asked for as a photo instead
  - reads no handwriting (requirements §9), and misses whatever isn't phrased the way it expects
  - sends nothing anywhere
- Between two strengths of a medicine on the list, it doesn't guess: it keeps the words as said, unlinked.

### Locally
- moto stands in for S3 and SQS as a server on port 4566. `scripts/services.sh` starts it, and `manage.py cloud_setup` makes the bucket and the queue. It keeps everything in memory, so stopping it loses the scans uploaded to it.
- The browser reaches it through the web dev server (`/s3`), so a phone on the Wi-Fi can upload too.
- The tests use moto inside the test process, and play the extraction service through its endpoints.

## Consequences
- **First deployment:** a private bucket, encrypted at rest, with CORS letting the web app PUT and GET; a rule that deletes uploads never confirmed; an SQS queue; somewhere to run the extraction service; and the shared token as a secret. These join the roadmap's first-deployment items.
- The names on the clinic's lists go to the provider. They say nothing about a patient, but an external provider would see the clinic's medicine list.
- An external provider with real data still needs the pre-release items for it ([D-0004](0004-automatic-assistance-scope.md)).
- Tesseract adds about 185 MB to `./env`. Without it, photos are saved and not read.
- `scripts/services.sh` now starts three things, and the extraction service is a third process to run (`docs/development.md`).

## Alternatives considered
- **Uploading through the backend:** no CORS to set up, but every file would pass through Django's memory and time. [D-0006](0006-tech-stack.md) chose uploads straight to S3.
- **Putting the text or the file's link in the message:** one request fewer, but patient text would wait in the queue, and what the service may see would be decided in two places.
- **Giving the service its own access to the bucket:** fewer steps in production, but it could read every scan. A signed link gives it one file for 5 minutes.
- **An external model provider now:** much better reading, but [D-0004](0004-automatic-assistance-scope.md) and [D-0007](0007-local-dev-environment.md) limit it to made-up data until its terms are settled, and it needs an account and a key. The interface is ready for one.
- **Copying confirmed fields into the visit:** the doctor would then remove what they didn't want. Principle 3 says suggestions, never decisions.
- **Reading text in the browser, without the service:** instant, and no queue, but providers couldn't be swapped or measured in one place.

## Open points for review
- Only a doctor confirms what was read. It could be a clinic permission, like the others.
- What is confirmed stays on the scan. Confirmed medicines could later feed a list of the patient's current medicines, and a confirmed result the test's result.
- "Add all" in fill from text, while scans are confirmed one by one.
- Fill from text doesn't suggest visit details such as weight and BP.
- A scan whose upload never finishes leaves a pending row, and maybe a file; nothing clears them yet.
- 10 MB, and 3 minutes before a job is given up, are guesses.
- Scans aren't printed, on the patient's copy or the full record.
- Which external provider to measure first, on made-up documents.
