# D-0013: Prescription sets, the test list and test results

- **Date:** 2026-11-07
- **Status:** proposed. Built in prototype slice 4 for the user to review.

## In short
- A prescription set is a named group of medicines, precautions, procedures and tests, tagged with symptoms. A visit suggests the sets whose tags match its symptoms.
- Using a set, or repeating the last prescription, adds the rows the visit doesn't have yet. Everything stays editable.
- Tests come from the clinic's test list, with instructions and a price.
- A test's result is typed in on the test, at any time, including after the visit is finished. The visit is not reopened.

## Context
Requirements §3 asks for the doctor's own sets, starting from a ready-made list, suggested by symptom tags, and for "repeat last prescription". §5 asks for a test list whose prices feed the bill, and for results typed in by the doctor (scans come with roadmap slice 8). The roadmap also left open how a visit changes when test results come back.

## Decision

### Prescription sets
- Sets belong to the clinic and are kept as a table. Each has a name, symptom tags, and rows as a visit keeps them: medicines (with dose, how often, when, for how long and a note), precautions, procedures and tests.
- **Suggested by symptoms.** A visit shows the sets with a tag equal to one of its symptoms, ignoring case, the most matches first. Any other set can be picked from a list.
- **Applying a set** adds each row whose name isn't already in its section, so applying twice adds nothing. A medicine from the clinic's list with no dose in the set gets its dose as if picked: from its rules, or its usual dose ([D-0012](0012-medicines-and-dose-rules.md)). A dose written in the set is kept, and the visit offers the rules' dose if it differs.
- **Repeat last prescription** adds the rows of the patient's newest past visit that has any, with their doses as written. The rules' dose is offered where it differs, for example after a child has grown.
- **Making and changing sets.** Only a doctor can make, change or delete a set: on the Sets screen, or by saving a visit's rows as a set. Saving from a visit leaves out the doses of medicines on the clinic's list unless asked, because a dose worked out for one patient (per kg) is wrong for the next.
- An optional starter list has a few common sets with no doses.

### The test list
- Tests are a table belonging to the clinic, with a name, instructions for the patient (such as fasting) and a price for the bill (roadmap slice 5). A test no longer offered is turned off.
- A test in a visit points at the test it was picked from. Picking copies its instructions into the test's note.
- The list is kept in the admin panel until the settings screens (roadmap slice 10). An optional starter list has common tests without prices.

### Test results
- A result is typed in on the test it belongs to, as written on the report.
- It is kept apart from what the visit saves as people type. So it can be added once the visit is finished, also from a later visit's list of past visits, which is where a patient usually brings a report.
- Whoever may write in a visit ([D-0010](0010-more-clinic-permissions.md)) may add or change a result. Each result shows who wrote it and when. Removing the test from the visit removes its result.

### Not decided here
- **How long a visit lasts** (one visit for the patient's whole stay that day, or a "New visit" button) moves to slice 5, with hand-off. Results don't depend on it, because they attach to the test.

## Consequences
- Results don't change the visit's content or its version, so they never clash with someone typing in the visit.
- The activity log (roadmap slice 9) should record results, since they change after a visit is finished.
- A set applied in a visit is copied into it, so changing or deleting the set later doesn't change past visits.

## Alternatives considered
- **Reopening a finished visit for results:** everything would be editable again, which is more than a result needs, and it blurs what the doctor wrote at the visit.
- **An addendum, a separate note added to a finished visit:** more general, but results would be free text apart from their test. It can come later for other kinds of late changes.
- **Sets per doctor:** right for a clinic with several doctors, not needed with one. The set records who made it, so splitting by doctor later is possible.
- **A set replacing the visit's rows:** simpler to explain, but it would wipe what the doctor already wrote.
- **Matching tags by words within symptoms ("fever" in "high fever"):** catches more, but suggests sets for unrelated symptoms. Tags match whole symptom names from the clinic's list.
