# D-0016: Live updates and editing a section

- **Date:** 2026-11-09
- **Status:** proposed. Built in prototype slice 7 for the user to review.

## In short
- Open screens keep a stream to the server (server-sent events, through Redis) and refetch as soon as something changes, instead of checking every few seconds.
- An event only says what changed. The screen fetches it through the normal API, so no patient data passes through Redis or a stream.
- Screens still check on a slow timer, because some changes have nothing to announce them. Without a stream they check as often as before.
- The backend now runs on Uvicorn, because a stream needs an ASGI server.
- One device edits a section of a visit at a time. Others see who has it, and can ask for it. It passes over when the editor agrees or stops typing.
- This is a courtesy, not a guarantee: saving doesn't depend on it, and the version check and merge ([D-0009](0009-visit-record-storage.md)) still protect the record.
- A patient sent to the nurses sees "go to the nurse" on their status page until the nurses are done.
- If Redis is away, everything still works, more slowly: screens go back to checking on a timer, and nothing is locked.

## Context
[D-0006](0006-tech-stack.md) chose server-sent events through Redis for live updates, but not which server runs them. Until now, screens polled: the queue and the status page every 5 seconds, an open visit and the Tasks screen every 10. [D-0009](0009-visit-record-storage.md) left two people typing in one section stopping one of them, with a way to ask for a section planned for this slice. [D-0014](0014-billing-and-handoff.md) left the patient's status page saying "complete" while they still had to see the nurses.

## Decision

### The server: Uvicorn
- A stream stays open for minutes, which takes an async view under an ASGI server. Under `runserver`, or any WSGI server, each one would hold a thread for good.
- Uvicorn, because the extraction service (FastAPI, [D-0006](0006-tech-stack.md)) needs it anyway, so there is one server to know. It adds two small packages.
- `runserver` still works for an afternoon's debugging. The stream answers 503 there, and screens poll as they used to.

### What an event carries
- An event names what changed: `queue`, `handoffs`, `visit` (with its ID and, after a save, its version), `patient`, `editing` (with the visit's ID) or `settings`. Nothing else.
- The screen refetches through the API, where every permission check already is. There is no second place to get them right, and hiding the cost from nurses ([D-0014](0014-billing-and-handoff.md)) can't leak through a stream.
- Events go out after the transaction commits, so a refetch can't find the old copy. Each write says what it changed, in the code that does it.

### Two streams
- `GET /api/events`, for staff: the clinic's queue and staff events. It needs a login.
- `GET /api/public/tokens/{key}/events`, for a patient's status page: only that the queue moved. It needs a real token whose page is on, and stops once the token can't change any more.
- A stream ends after 5 minutes and the browser reconnects, which checks the login or token again. A phone logged out elsewhere can hear pings for up to that long, and they say nothing about anyone.
- A screen refetches each time its stream opens, to catch what it missed. Events aren't stored or replayed.
- A hidden tab closes its stream, and reconnects and catches up when it is shown again.
- A stream gives up its database connection as soon as the checks are done. Otherwise each waiting phone would hold one.
- Each server process takes up to 500 streams. Beyond that, screens poll.

### The slow timer stays
- OPD hours opening, a session ending, the day's code changing and edits in the admin panel have no request that could announce them. A lost event must not leave a screen wrong for long, either.
- With a stream open, screens check every 60 seconds. Without one, they check as often as before.

### Editing a section
- The sections are those of [D-0014](0014-billing-and-handoff.md)'s passing on: visit details, symptoms, analysis and notes, medicines, precautions, procedures and tests.
- The first device to type in a section has it. Each open tab counts as a device, so one person on a laptop and a phone is two.
- Others see "Demo Nurse is editing Medicines", the section is read-only there, and it updates as the editor's changes save.
- Someone who may write in the visit can **ask for it**. The editor is asked to pass it over or keep editing.
  - Passing over saves what was typed first, so it reaches whoever asked.
  - If the editor stops typing for 8 seconds, it passes by itself.
  - If they keep it, whoever asked is told, and can ask again.
- A section nobody has typed in for 20 seconds is free again, for anyone.
- Leaving the visit frees what the device held, or passes it to whoever asked. Finishing or discarding the visit ends all claims.
- A prescription set writes in several sections, so it can't be added while someone else has one of them. Finishing warns when someone else is still editing, without stopping the doctor.
- Claims are short-lived state in Redis. **Saving never checks them.** The version check and the merge are what protect the record, as before. Claims only make clashes rare.

### The status page and the nurses
- A token finished with a hand-off to the nurses stays `done`, as [D-0014](0014-billing-and-handoff.md) decided. The status page gets one more field, and says "go to the nurse" until the nurses mark that hand-off done. It says nothing else about the visit.

### When Redis is away
- Writes go on. An event that can't be sent is logged, and a Redis that doesn't answer costs a save at most a quarter of a second.
- Streams answer 503, and screens poll, trying a stream again every 30 seconds.
- Nothing is locked, and the merge does the work.
- The QR form's rate limit, also kept in Redis, lets patients through rather than failing the form. They still need the day's code.

## Consequences
- The backend's start command changes ([development](../development.md)), and its tests for this slice need Redis running, as they do PostgreSQL.
- **Hosting:** the first deployment needs something that holds connections open. Serverless functions rule themselves out unless screens stay on polling. A load balancer's idle timeout must be over 20 seconds (the keep-alive), and it must not buffer responses.
- Browsers allow six connections per server over HTTP/1.1, so many visible tabs would run out. Serving over HTTP/2 removes the limit; a hidden tab closing its stream softens it until then.
- A stream costs one Redis connection and one idle thread. That is plenty for one clinic's staff and waiting phones, and a shared subscriber per process is the next step if it ever isn't.
- A restart cuts every stream. Browsers reconnect by themselves within seconds.
- A session is extended each time a stream reconnects, so a tab left open and visible keeps its login, as polling did.

## Alternatives considered
- **WebSockets:** two-way, which nothing here needs. Staff write through the API anyway. They would also need Django Channels. [D-0006](0006-tech-stack.md) already chose against them.
- **Daphne:** it would keep the `runserver` command, but brings Twisted and a second server next to the extraction service's.
- **Sending the changed data in the event:** fewer requests, but every event would need its own permission checks, and patient data would pass through Redis.
- **Removing polling altogether:** simpler, but screens would go stale on anything without an event, for as long as the tab stays open.
- **Refusing a save from a device without the claim:** a real lock, but a claim that lapsed or a Redis that is away would stop people saving. Principle 2 says manual always works.
- **Claiming when a box gets the cursor:** claims would be sooner, but clicking around a visit would mark sections as being edited when nobody is typing.
- **One section per device at a time:** moving on would free a section straight away, but a prescription set needs several at once, and asking for one whose editor moved on takes only 8 seconds.

## Open points for review
- The timings: 20 seconds to lapse and 8 to pass over are guesses, to try with the doctor.
- Read-only while someone else has a section, rather than only showing who has it. That is what "one device edits a section at a time" asks for, but it may feel strict on the day.
- Visit details is one section, though its fields merge one by one. A nurse taking vitals holds all of them for the moment she types.
- Typing a test's result is unavailable while someone else has the Tests section, though a result saves separately.
- Someone who may only read a visit doesn't see who is editing it.
- Passing a section to someone ([D-0014](0014-billing-and-handoff.md)) doesn't hand over editing it. The roadmap said it could; it isn't built.
- "Go to the nurse" also shows when the doctor sent the patient to one named person, who may not be a nurse.
