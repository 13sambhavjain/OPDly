# D-0014: Billing, hand-off and the nurse task list

- **Date:** 2026-11-08
- **Status:** proposed. Built in prototype slice 5 for the user to review.

## In short
- A visit's bill adds up the prices of its medicines, procedures and tests from the clinic's lists, plus an optional consultation fee. Rows without a price are named, not charged.
- The total follows the rows until someone types a total, the doctor locks it, or the cash is marked collected. Then it stays fixed, and the screen says if the rows now add up to something else.
- On finishing, the doctor sends the patient to the nurses (all of them, or one person) or straight to the patient. A patient sent to the nurses shows on the Tasks screen with what to give, do and explain, each ticked off as it's done.
- Anyone on staff can pass the patient, or one section of the visit, to someone else for attention, with a message.
- One visit covers the patient's stay in the OPD that day. A doctor can reopen a visit finished today. A new problem the same day gets a new token, and so a new visit.

## Context
Requirements §6 and §7 ask for a cost worked out from medicines, procedures and tests, a total the doctor can change and lock, a clinic setting for whether nurses see the cost, cash marked collected before the hand-off, a hand-off to the nurses or straight to the patient, and a nurse task list. The roadmap carried two questions into this slice: how long a visit lasts, and passing a patient or a section to someone. Tests had a price since [D-0013](0013-prescription-sets-and-tests.md); medicines and procedures had none, and there was no procedure list.

## Decision

### Prices
- Medicines get a price on the clinic's list. It is what the clinic charges when it gives the medicine in a visit, such as a strip or a bottle. A medicine without a price is one the patient buys elsewhere.
- A procedure list joins the test list, with a name, instructions for whoever does it, and a price. A procedure in a visit points at the one it was picked from, as tests do. Picking one copies its instructions into its note. Prescription sets keep the link too.
- A clinic can set a consultation fee, added to every bill. By default there is none.
- While the visit is in progress, the bill uses the lists' current prices. When the visit is finished, each row's price and the fee are copied onto the visit, so a later change to a list doesn't change an old bill.
- Rows typed by hand, or picked from a list without a price, are left off the bill and named under it, so nothing is left out unnoticed.

### The total
- The total is what the rows add up to, unless:
  - someone typed a total in its place, or
  - a doctor locked it, or
  - the cash is marked collected.
- In those cases the amount stays as it was. If the rows change afterwards, the bill shows what they now add up to, with a button to use that amount.
- Nurses can change a total that isn't locked. Only a doctor can lock or unlock it, or change it while it is locked. While the cash is marked collected, nobody can change it; undoing the collection comes first.
- Unlocking, or undoing the collection, lets the total follow the rows again, unless someone typed it.

### Who sees the cost
- A clinic setting decides whether nurses see the cost. By default they do. When they don't, nurses get no bill, no prices on the lists, and no consultation fee on the Settings screen.
- Whoever sees the cost can mark the cash collected, or undo that.
- A doctor changes the setting and the fee on the Settings screen.

### Hand-off when finishing
- Finishing a visit asks where the patient goes next. The nurses are offered first when the visit has medicines, procedures or precautions.
  - **To the nurses**: every nurse, or one staff member, with an optional message.
  - **Straight to the patient**: nobody gets a task.
- The finish dialog shows the bill, so the doctor can mark the cash collected first. It isn't required: a bill not yet collected shows on the nurses' list as still to collect.
- The visit records where the patient was sent. The token is done in both cases.

### The nurse task list
- The tasks are the visit's medicines to give, procedures to do and precautions to explain. Tests are done outside the OPD and aren't tasks.
- Each task is ticked on its row in the visit, with who and when, and can be unticked. Ticks are kept apart from what the visit saves as people type, like test results. A tick doesn't change the visit's content.
- If a ticked row changes afterwards (its name, note, dose, how often, when or for how long), usually after the visit is reopened, the tick comes off and the task shows as **updated**, so it is done again as it is now. A hand-off marked done that carries the task goes back on the Tasks screen. Ticking it again clears the flag. A save that leaves the row as it was keeps the tick.
- Anyone on staff can tick a task, also on a finished visit.
- The Tasks screen lists what is passed to the logged-in user by name and what is passed to the nurses, oldest first, and what was done today. Doctors see the nurses' list too. The Tasks tab shows how many are waiting for the user. It refreshes every 10 seconds until live updates (roadmap slice 7).
- A hand-off is marked done by anyone on staff. If some of its tasks aren't ticked, the screen asks first and names them; the user cancels or marks it done anyway.

### Passing a patient or a section
- Anyone on staff can pass the whole patient, or one section of the visit, to one person or to the nurses, with a message. It appears on their Tasks screen. A section with medicines, procedures or precautions carries its tasks.
- Passing gives no extra permission. Who may write in the visit is still the clinic's setting ([D-0010](0010-more-clinic-permissions.md)). Asking for a section someone else is editing comes with roadmap slice 7.

### How long a visit lasts
- One visit covers the patient's stay in the OPD that day, for example going for a test and coming back with the result.
- A doctor can reopen a visit finished on the same day. Everything in it can be changed again, and its token goes back to "with the doctor". An open hand-off to the nurses stays open, with its tasks; finishing again updates it rather than making a second one.
- A visit from an earlier day isn't reopened. Results still go on the test at any time (D-0013).
- A visit that was finished once can't be discarded after it's reopened ([D-0011](0011-history-by-reference.md): finished visits aren't deleted).
- A separate visit on the same day comes from a new token, as before. There is no separate "New visit" button.

## Consequences
- The bill is worked out when it is shown, from the rows, so it never drifts from the visit while the total follows the rows.
- A later change to a list's price doesn't change the bills of finished visits.
- The activity log (roadmap slice 9) should record changed, locked and collected totals, reopened visits, and ticked tasks.
- The patient's status page doesn't yet say "go to the nurse". It could, once live updates arrive.

## Alternatives considered
- **Changing each line's price instead of the total:** more precise, but the requirement asks for the total, and lines need quantities first (open below).
- **Freezing prices when a row is added:** a price corrected on the list during the day wouldn't reach visits in progress.
- **Keeping a tick when its row changes:** the nurse would never see that the dose changed after giving the old one.
- **Refusing to mark a hand-off done with tasks unticked:** a patient may refuse an injection, or leave; warnings never block (requirements, principle 4).
- **A separate task record per hand-off:** tasks would be done twice when a section was passed and then the whole patient. A tick belongs to the row: the medicine was given once.
- **A "with the nurses" token status:** the queue and the patient's status page would need another state. The Tasks screen shows who is with the nurses.
- **Making cash collected required before handing off to the nurses:** stricter, but when the nurses collect it, the doctor would have to tick it without taking it.
- **A "New visit" button:** a same-day return for the same problem fits better as a reopened visit, and a new problem already gets a new token.
- **Passing a section with write access for that section:** needs editing a section at a time, which comes with slice 7.

## Open points for review
- Medicines have one price each, with no quantity. A clinic charging per tablet would change the total by hand.
- Nurses see the cost by default.
- The consultation fee is an addition the requirements don't mention.
