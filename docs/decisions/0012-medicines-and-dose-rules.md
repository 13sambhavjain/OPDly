# D-0012: The medicine list and how dose rules work

- **Date:** 2026-11-07
- **Status:** proposed. Built in prototype slice 3 for the user to review.

## In short
- Each clinic has its own list of medicines. A medicine has a usual dose and instructions, and can have dose rules.
- A medicine's rules are read in order. The first rule that fits the patient gives a dose, a warning, or both. When no rule fits, the usual dose applies.
- If a rule can't be checked because something isn't recorded, such as the weight, OPDly asks for it. It never moves on to a rule meant for someone else.
- A new or changed rule is a draft. A doctor tries it on sample patients and then makes it live. Visits use live rules only.
- Picking a medicine fills in the dose once. If the rules later suggest a different dose, the screen offers it and the doctor chooses.

## Context
Requirements §4 asks for a drug list kept by the doctor, dose rules on any field with exceptions, doses that fill in and stay editable, and rules tried on sample patients before they go live. [D-0001](0001-clinic-configurable-core.md) fixed the outline: "conditions on fields, with exceptions, lead to a suggested dose or a warning", never free-form code. A wrong rule silently suggests a wrong dose, so the format has to be easy to read back and hard to misapply.

## Decision

### The medicine list
- Medicines are a table, one row per medicine, belonging to the clinic ([D-0009](0009-visit-record-storage.md): catalogues that records point at are tables). A medicine row in a visit points at the medicine it was picked from, or at nothing when typed by hand.
- A medicine has a name as printed, a form, its generic ingredients with strengths, the unit a dose is counted in (tab, ml), and the mg of the dosing ingredient in one unit (needed for doses per kg). It also has a usual dose, how often, when, for how long and precautions. A medicine no longer used is turned off, not deleted.
- An optional starter list has common OPD medicines with their names, forms and ingredients only. It has no doses or rules: those are the doctor's to write.
- Until the settings screens (roadmap slice 10), medicines and rules are added and changed in the admin panel. Rules are tried and made live in the app.

### Rules
- A rule has conditions, all of which must hold, and an outcome.
- Conditions can check: age in years or months on the visit's date, gender, an ongoing special condition (has or doesn't have), and any of the clinic's visit or patient fields. Numbers are compared in the unit the condition names, after converting the recorded value.
- The outcome is any of:
  - a fixed dose, such as "5 ml"
  - a dose per kg of weight, with an optional maximum per dose. It is worked out from the visit's weight in kg and the medicine's strength, rounded to the medicine's step (half a tablet, half a ml), and kept at or under the maximum.
  - how often and for how long, replacing the medicine's usual ones
  - a warning, shown in red beside the medicine. It never blocks.
- A medicine's rules are read from the lowest number up, and the first that fits is used. So a narrower rule (pregnancy, a small child) goes before a broader one. When none fits, the medicine's usual dose applies.
- **A condition on something not recorded is unknown, not false.** If a rule could fit but can't be checked, OPDly stops and asks for that value ("Record Weight to get a dose") instead of trying the next rule. A rule that is already ruled out by something known (an adult, for "age under 12") is passed over without the missing value.
- Every suggestion says how it was worked out, for example "15 mg/kg × 13 kg = 195 mg → 4 ml".

### Trying rules and making them live
- A rule starts as a draft. The medicine's screen shows what every rule, drafts included, gives for the clinic's sample patients, and for one the doctor describes. Nothing is saved.
- Only a doctor makes a rule live, or takes it back to draft. A rule that no longer fits the clinic's fields can't go live.
- Changing what a live rule does (its conditions, outcome or order) puts it back to draft, so it is tried again.
- The sample patients are a clinic setting, with seven defaults: a baby, children with and without a recorded weight, adults, a pregnant woman and an older adult with kidney disease.

### In the visit
- Typing or picking a name from the clinic's list links the medicine row to it.
- The dose, how often, when, for how long and the precautions fill in once, when the medicine is picked, using the visit fields on screen even before they are saved. They stay editable.
- After that, a different suggestion (the weight was typed or corrected later) is offered beside the medicine, with a button to use it. It is never applied by itself: a half-typed weight could otherwise change a dose.
- Rules are worked out on the server, in one place, so the visit and the try screen give the same answer.

### Banned fixed-dose combinations
- A list of banned combinations, matched by ingredient names, is kept as national reference data, not per clinic.
- A clinic setting turns the warning on (the default) or off. A medicine on the list with the same ingredients as a banned combination gets a red warning on the medicine list and in the visit. The warning names the notification, says strengths and forms also matter, and never blocks.
- The list is empty until a maintained source is chosen ([pre-release checklist](../roadmap.md#pre-release-checklist)). Medicines typed by hand aren't checked.

## Consequences
- New kinds of conditions or outcomes (a daily maximum, a dose per m² of body surface) need a code change. New rules don't.
- A clinic's visit field `weight` must be recorded in a unit that converts to kg for doses per kg.
- The demo data has a few example rules, marked as examples. A real clinic writes and checks its own.
- Dose suggestions may count as clinical decision support under CDSCO's guidance on medical-device software. That is already a pre-release check before offering OPDly to another clinic.

## Alternatives considered
- **The ZEN rules engine** ([ideas](../ideas.md#rules-engine)): decision tables and a visual editor, but a large dependency for a handful of condition kinds, and its tables don't express "unknown stops here" without extra work.
- **Formulas or scripts in rules:** flexible, but D-0001 rules out free-form code, and they are hard for a doctor to read back.
- **Falling through to the next rule when a value is missing:** simpler, but a child without a recorded weight would get the adult rule.
- **No dose when no rule fits:** safer-sounding, but a warning-only rule (say, for allergies) would then stop the usual dose for everyone else.
- **Refilling the dose whenever the weight changes:** convenient, but it would overwrite what the doctor wrote, and act on half-typed numbers.
- **Working out doses in the web app:** instant, but the rules would then exist in two languages and could disagree.
- **A banned list per clinic:** fits the rule that every record belongs to a clinic, but the bans are national and each clinic would keep its own copy.
