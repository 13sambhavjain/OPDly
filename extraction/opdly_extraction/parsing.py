"""Finding fields in text by pattern: the reading behind the "rules" provider.

Two entry points:

- `parse_text`: what a doctor dictated or typed in a visit, such as "fever for
  3 days, dry cough, paracetamol 500 twice a day for 3 days". Everything is
  placed somewhere: what isn't recognised comes back as a note.
- `parse_document`: the text of a scanned prescription or report. Only what is
  recognised comes back; the scan itself keeps the rest.

Names are spelled the clinic's way only when the text clearly means one item on
the clinic's list. Between two strengths of a medicine it doesn't guess.
"""

import re
from datetime import date

from .schemas import Hints, Suggestion

# ---------------------------------------------------------------- durations

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10,
    # Hindi, as voice typing writes it in Latin letters.
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "saat": 7, "aath": 8, "das": 10,
}  # fmt: skip
UNIT_WORDS = {
    "hour": "hour", "hours": "hour", "hr": "hour", "hrs": "hour", "ghante": "hour",
    "ghanta": "hour",
    "day": "day", "days": "day", "din": "day", "dino": "day", "dinon": "day",
    "week": "week", "weeks": "week", "wk": "week", "wks": "week", "hafte": "week",
    "hafta": "week", "hafton": "week",
    "month": "month", "months": "month", "mahine": "month", "mahina": "month",
    "mahino": "month",
    "year": "year", "years": "year", "yr": "year", "yrs": "year", "saal": "year",
}  # fmt: skip


def _any(words) -> str:
    return "|".join(sorted((re.escape(w) for w in words), key=len, reverse=True))


_UNIT = _any(UNIT_WORDS)
_LEAD = (
    r"(?:for the (?:last|past)|since the last|for (?:last|past)|since last|"
    r"for|since|from|past|last|pichh?le|x|×)"
)
DURATION = re.compile(
    rf"(?:\b{_LEAD}\s+)?"
    rf"(?:(?<![\w.])(?:(?P<range>\d+\s*(?:[-–]|to)\s*\d+)|(?P<n>\d+(?:\.\d+)?|{_any(NUMBER_WORDS)}))"
    rf"\s*(?P<unit>{_UNIT})"
    rf"|\b(?P<vague>(?:a\s+)?few|(?:a\s+)?couple\s+of|several)\s+(?P<vague_unit>{_UNIT}))"
    rf"\b(?:\s+(?:se|ago))?"
    # "for a week": "a" counts as one only after for or since, so "twice a day" isn't a duration.
    rf"|\b(?:for|since|from|past|last)\s+(?P<a>an?)\s+(?P<a_unit>{_UNIT})\b",
    re.IGNORECASE,
)
SINCE = re.compile(
    r"\b(?:since|from)\s+(?P<when>yesterday|last night|this morning|morning|today|"
    r"last week|last month|childhood|birth)\b"
    r"|\b(?P<hindi>kal|aaj|subah|raat)\s+se\b",
    re.IGNORECASE,
)
_HINDI_SINCE = {"kal": "yesterday", "aaj": "today", "subah": "this morning", "raat": "last night"}


def _plural(count: float, unit: str) -> str:
    number = f"{count:g}"
    return f"{number} {unit}" if count == 1 else f"{number} {unit}s"


def find_duration(text: str) -> tuple[str, tuple[int, int]] | None:
    """A duration in the text, tidied ("3 days"), and where it is."""
    match = DURATION.search(text)
    since = SINCE.search(text)
    if since and (not match or since.start() < match.start()):
        when = since.group("when") or _HINDI_SINCE[since.group("hindi").lower()]
        return f"Since {when.lower()}", since.span()
    if not match:
        return None
    if match.group("a"):
        return _plural(1, UNIT_WORDS[match.group("a_unit").lower()]), match.span()
    if match.group("vague"):
        unit = UNIT_WORDS[match.group("vague_unit").lower()]
        vague = " ".join(match.group("vague").lower().split())
        vague = vague if vague.startswith(("a ", "several")) else f"a {vague}"
        return f"{vague.capitalize()} {unit}s", match.span()
    if match.group("range"):
        said = re.sub(r"\s*(?:[-–]|to)\s*", "-", match.group("range"))
        return f"{said} {UNIT_WORDS[match.group('unit').lower()]}s", match.span()
    raw = match.group("n").lower()
    count = float(raw) if raw[0].isdigit() else NUMBER_WORDS[raw]
    return _plural(count, UNIT_WORDS[match.group("unit").lower()]), match.span()


# ------------------------------------------------ how a medicine is taken

_DASH = r"\s*[-–—]\s*"
_PART = r"(?:[0-3]|½|1/2)"
_COUNT = r"(?:\d+|one|two|three|four|five|six)"
FREQUENCY = [
    re.compile(rf"(?<![\w/.-]){_PART}{_DASH}{_PART}{_DASH}{_PART}(?:{_DASH}{_PART})?(?![\w/.-])"),
    re.compile(r"\b(?:od|bd|bid|tds|tid|qid|qds|sos|stat|hs)\b", re.IGNORECASE),
    re.compile(
        rf"\b(?:once|twice|thrice|{_COUNT}\s*times?)\s+(?:(?:a|per|in a|every)\s+day|daily)\b",
        re.IGNORECASE,
    ),
    re.compile(rf"\bevery\s+{_COUNT}\s*(?:hours?|hrs?)\b", re.IGNORECASE),
    re.compile(r"\bdin\s+(?:mein|me)\s+(?:ek|do|teen|char|chaar|\d+)\s+baar\b", re.IGNORECASE),
    re.compile(r"\b(?:when|if|as)\s+(?:needed|required|necessary)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:in the |at |every )?(?:morning and (?:night|evening)|morning|night|evening)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:once\s+)?daily\b", re.IGNORECASE),
]
ABBREVIATIONS = {"od", "bd", "bid", "tds", "tid", "qid", "qds", "sos", "stat", "hs"}
# Wording for when to take it, mapped onto the visit screen's own choices.
TIMING = [
    (r"\bafter\s+(?:food|meals?|eating|khana)\b|\bkhane\s+ke\s+baad\b", "After food"),
    (r"\bbefore\s+(?:food|meals?|eating|khana)\b|\bkhane\s+se\s+pehle\b", "Before food"),
    (r"\bwith\s+(?:food|meals?)\b|\bkhane\s+ke\s+saath\b", "With food"),
    (r"\b(?:on\s+(?:an\s+)?)?empty\s+stomach\b|\bkhali\s+pet\b", "Empty stomach"),
    (r"\b(?:at\s+)?bed\s?time\b|\bbefore\s+(?:sleep|sleeping|bed)\b|\bsote\s+(?:samay|waqt)\b",
     "At bedtime"),
    (r"\b(?:after|before|with)\s+(?:breakfast|lunch|dinner|milk|water)\b", ""),
]  # fmt: skip
TIMING = [(re.compile(pattern, re.IGNORECASE), label) for pattern, label in TIMING]
_DOSE_UNITS = {
    "tab": "tab", "tabs": "tab", "tablet": "tab", "tablets": "tab", "goli": "tab",
    "cap": "cap", "caps": "cap", "capsule": "cap", "capsules": "cap",
    "ml": "ml", "drop": "drop", "drops": "drop", "puff": "puff", "puffs": "puff",
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp", "spoon": "spoon", "spoons": "spoon",
    "sachet": "sachet", "sachets": "sachet", "unit": "unit", "units": "unit",
}  # fmt: skip
DOSE = re.compile(
    rf"(?<![\w.])(?P<n>\d+(?:\.\d+)?|½|1/2|half|one|two|three)\s*(?P<unit>{_any(_DOSE_UNITS)})\b",
    re.IGNORECASE,
)
_DOSE_NUMBERS = {"half": "½", "1/2": "½", "one": "1", "two": "2", "three": "3"}
MARKER = re.compile(
    r"^(?:tab|tablet|cap|capsule|syp|syr|syrup|inj|injection|drops?|oint|ointment|cream|gel|"
    r"lotion|susp|suspension|inhaler|sachet)\b\.?\s*",
    re.IGNORECASE,
)


def _take(pattern: re.Pattern, text: str) -> tuple[str, str]:
    """The first match, and the text with it cut out."""
    match = pattern.search(text)
    if not match:
        return "", text
    return match.group(0), f"{text[: match.start()]} {text[match.end() :]}"


def _sentence(text: str) -> str:
    text = " ".join(text.split()).strip(" ,;:.-–—")
    return text[:1].upper() + text[1:]


def how_taken(text: str) -> tuple[dict[str, str], str]:
    """Dose, how often, when and for how long, and the text left once they are cut out."""
    found = {"dose": "", "frequency": "", "timing": "", "duration": ""}
    for pattern in FREQUENCY:
        said, text = _take(pattern, text)
        if said:
            tidy = re.sub(_DASH, "-", " ".join(said.split()))
            found["frequency"] = tidy.upper() if tidy.lower() in ABBREVIATIONS else _sentence(tidy)
            break
    for pattern, label in TIMING:
        said, text = _take(pattern, text)
        if said:
            found["timing"] = label or _sentence(said)
            break
    match = DOSE.search(text)
    if match:
        number = match.group("n").lower()
        unit = _DOSE_UNITS[match.group("unit").lower()]
        found["dose"] = f"{_DOSE_NUMBERS.get(number, number)} {unit}"
        text = f"{text[: match.start()]} {text[match.end() :]}"
    duration = find_duration(text)
    if duration:
        found["duration"], (start, end) = duration
        text = f"{text[:start]} {text[end:]}"
    return found, text


# ------------------------------------------------------- the clinic's lists

_GENERIC = {"mg", "ml", "mcg", "g", "gm", "iu", "per", "the", "and", "of"}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+(?:\.\d+)?", text.lower())


def _phrase(words: str) -> re.Pattern:
    """Matches the words as whole words, whatever the spacing."""
    pattern = r"\s+".join(re.escape(w) for w in words.lower().split())
    return re.compile(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", re.IGNORECASE)


class Lexicon:
    """The clinic's lists, turned into things that can be looked for in text."""

    def __init__(self, hints: Hints):
        self.medicines = [(_phrase(name), name) for name in _longest_first(hints.medicines)]
        # A medicine's first word ("paracetamol"), and the medicines that start with it.
        self.bases: dict[str, list[str]] = {}
        for name in hints.medicines:
            words = _tokens(name)
            if words and words[0].isalpha() and len(words[0]) >= 4:
                self.bases.setdefault(words[0], []).append(name)
        self.tests = _aliases(hints.tests)
        self.procedures = [(_phrase(name), name) for name in _longest_first(hints.procedures)]
        self.symptoms: list[tuple[re.Pattern, str, str]] = []
        for name in hints.symptoms:
            for alias in name.split("/"):
                alias = " ".join(alias.lower().split())
                if alias:
                    # "loose motions" also as "loose motion", and the other way round.
                    other = alias[:-1] if alias.endswith("s") else f"{alias}s"
                    for form in (alias, other):
                        self.symptoms.append((_phrase(form), form, name))
        self.symptoms.sort(key=lambda entry: len(entry[1]), reverse=True)

    def medicine(self, text: str) -> tuple[str | None, tuple[int, int]] | None:
        """A medicine named in the text: its name on the list (None when the text
        doesn't say which of several), and where it is."""
        for pattern, name in self.medicines:
            match = pattern.search(text)
            if match:
                return name, match.span()
        said = set(_tokens(text))
        for base, names in self.bases.items():
            match = _phrase(base).search(text)
            if not match:
                continue
            if len(names) == 1:
                return names[0], match.span()
            # Several strengths or forms: the one whose other words were said, if only one.
            scores = [len((set(_tokens(n)) - {base} - _GENERIC) & said) for n in names]
            best = max(scores)
            if best > 0 and scores.count(best) == 1:
                return names[scores.index(best)], match.span()
            return None, match.span()
        return None

    def medicine_starts(self, text: str) -> list[int]:
        """Where each medicine named in the text starts."""
        starts = {m.start() for pattern, _ in self.medicines for m in pattern.finditer(text)}
        for base in self.bases:
            starts.update(m.start() for m in _phrase(base).finditer(text))
        return sorted(starts)

    def test(self, text: str) -> str | None:
        return next((name for pattern, name in self.tests if pattern.search(text)), None)

    def procedure(self, text: str) -> str | None:
        return next((name for pattern, name in self.procedures if pattern.search(text)), None)

    def symptom(self, text: str) -> tuple[str, bool] | None:
        """A symptom on the list named in the text, and whether the text is only that."""
        bare = " ".join(text.lower().split())
        for pattern, form, name in self.symptoms:
            if pattern.search(text):
                return name, bare == form
        return None


def _longest_first(names: list[str]) -> list[str]:
    return sorted((n for n in names if n.strip()), key=len, reverse=True)


def _aliases(names: list[str]) -> list[tuple[re.Pattern, str]]:
    """Each test by its full name, its acronym in brackets ("(CBC)"), and its name
    without the brackets when no other test shares it."""
    found: dict[str, str | None] = {}
    for name in names:
        short = " ".join(re.sub(r"\([^)]*\)", " ", name).split())
        acronyms = re.findall(r"\(([A-Z][A-Z0-9]{1,6})\)", name)
        for alias in {name, short, *acronyms}:
            key = alias.lower()
            if not key:
                continue
            # Two tests under one alias: neither is meant by it.
            found[key] = name if key not in found or found[key] == name else None
        found[name.lower()] = name
    return [(_phrase(alias), found[alias]) for alias in _longest_first(list(found)) if found[alias]]


# --------------------------------------------------------- dictated text

_SPLIT = re.compile(r"[\n;।]+|(?<!\d)[.,](?!\d)|(?<=\d)[.,](?!\d)")
_AND = re.compile(r"\s+(?:and|aur|&|और)\s+", re.IGNORECASE)
_FILLER = re.compile(
    r"^(?:(?:the\s+)?patient|pt|he|she|has|have|having|had|is|complains?\s+of|complaining\s+of|"
    r"c/o|suffering\s+from|presents?\s+with|with|also|and|then|there\s+is)\b[\s:,-]*",
    re.IGNORECASE,
)
_GIVE = re.compile(r"^(?:give|start|prescribe|take|add|continue)\b[\s:,-]*", re.IGNORECASE)
PRECAUTION = re.compile(
    r"^(?:avoid|drink|take\s+rest|bed\s+rest|rest\b|do\s+not|don'?t|no\s+\w+|plenty\s+of|steam|"
    r"gargles?|warm|keep|use\s+(?:a\s+)?mask|light\s+diet|soft\s+diet|review|follow[\s-]?up|"
    r"come\s+back|return\s+if|less\s+\w+|low[\s-]+\w+|reduce|cut\s+down|"
    r"(?:daily\s+|morning\s+)?walk|exercise|(?:stop|quit)\s+smoking)",
    re.IGNORECASE,
)
# Asking for tests. After the first group, whatever follows is taken as a test;
# after the second ("do", "get"), only what is on the list or sounds like a test.
_ORDER = re.compile(
    r"^(?:(?P<clear>advise[d]?|adv|order|send\s+for|investigations?|inv)|do|get|check)\b[\s:,-]*",
    re.IGNORECASE,
)
TEST_WORD = re.compile(
    r"\b(?:test|x-?ray|ultrasound|usg|ecg|echo|mri|ct|scan|culture|profile|count)\b",
    re.IGNORECASE,
)


def _strip_filler(text: str) -> str:
    previous = None
    while previous != text:
        previous, text = text, _FILLER.sub("", text.strip(" ,;:.-–—"))
    return text.strip(" ,;:.-–—")


def _chunks(text: str, lexicon: Lexicon) -> list[str]:
    """The text in pieces that each say one thing, as far as punctuation, durations
    and medicine names show where one thing ends."""
    pieces = []
    for chunk in _SPLIT.split(text):
        chunk = chunk.strip()
        if not chunk:
            continue
        if PRECAUTION.match(chunk):
            pieces.append(chunk)
            continue
        # Dictation often has no commas: a second medicine name starts a new piece.
        cuts = [0, *lexicon.medicine_starts(chunk)[1:], len(chunk)]
        for start, end in zip(cuts, cuts[1:], strict=False):
            pieces.extend(_after_durations(chunk[start:end]))
    return [p for p in (piece.strip() for piece in pieces) if p]


def _after_durations(chunk: str) -> list[str]:
    """Cut after each duration: "fever for 3 days cough 2 days" is two things."""
    pieces, rest = [], chunk
    while True:
        found = find_duration(rest)
        if not found:
            return [*pieces, rest]
        start, end = found[1]
        if _strip_filler(rest[:start]):
            cut = end
        else:
            # The duration comes first ("do din se bukhar"): it belongs to what
            # follows, up to the next duration.
            following = find_duration(rest[end:])
            cut = end + following[1][0] if following else len(rest)
        if not rest[cut:].strip():
            return [*pieces, rest]
        pieces.append(rest[:cut])
        rest = rest[cut:]


def _medicine(chunk: str, lexicon: Lexicon) -> Suggestion | None:
    body = _GIVE.sub("", _strip_filler(chunk))
    marked = MARKER.match(body)
    listed = lexicon.medicine(body)
    if not marked and not listed:
        return None
    name = listed[0] if listed else None
    if name is not None:
        # The name's own strength ("250 mg/5 ml") isn't the dose: read around it.
        start, end = listed[1]
        taken, rest = how_taken(f"{body[:start]} {body[end:]}")
    else:
        taken, rest = how_taken(body)
    if name is None:
        # Not on the list, or the text doesn't say which strength: the words as said.
        name = _sentence(re.sub(r"\s+(?:for|x|×|since)\s*$", "", " ".join(rest.split())))
    if not name:
        return None
    return Suggestion(section="medicines", values={"name": name, **taken, "note": ""}, source=chunk)


def _tests(chunk: str, lexicon: Lexicon) -> list[Suggestion] | None:
    """Tests asked for in this piece, or None when it isn't about tests."""
    body = _strip_filler(chunk)
    ordered = _ORDER.match(body)
    clear = bool(ordered and ordered.group("clear"))
    if ordered:
        body = body[ordered.end() :]
    found = []
    for part in _AND.split(body):
        part = part.strip(" ,;:.-–—")
        name = lexicon.test(part)
        if name is None and part and len(part) <= 80 and (clear or TEST_WORD.search(part)):
            name = _sentence(part)
        if name is None:
            # Something here isn't a test: leave the whole piece to be read another way.
            return None
        found.append(Suggestion(section="tests", values={"name": name, "note": ""}, source=chunk))
    return found or None


def _symptoms(
    chunk: str, lexicon: Lexicon, labelled: bool = False
) -> tuple[list[Suggestion], list[str]]:
    """Symptoms in this piece, and the parts of it that are something else.

    `labelled`: the piece is under a heading such as "C/O:", so every short part
    of it is a symptom, recognised or not.
    """
    symptoms, other = [], []
    for part in _AND.split(chunk):
        duration = find_duration(part)
        said = part
        if duration:
            start, end = duration[1]
            said = f"{part[:start]} {part[end:]}"
        said = _strip_filler(" ".join(said.split()))
        listed = lexicon.symptom(said)
        named = labelled and 0 < len(said) <= 60
        if not said or not (listed or duration or named):
            other.append(part.strip())
            continue
        name = listed[0] if listed and listed[1] else _sentence(said)
        symptoms.append(
            Suggestion(
                section="symptoms",
                values={"name": name, "duration": duration[0] if duration else ""},
                source=chunk,
            )
        )
    # "fever and cough for 3 days": the duration is said once, for both.
    if len(symptoms) > 1 and symptoms[-1].values["duration"]:
        for symptom in symptoms[:-1]:
            symptom.values["duration"] = (
                symptom.values["duration"] or symptoms[-1].values["duration"]
            )
    return symptoms, [part for part in other if part]


def _continues(chunk: str, previous: Suggestion | None) -> bool:
    """A piece that only adds how or how long to the thing before it, e.g.
    "paracetamol, twice a day, for 3 days"."""
    if previous is None or previous.section not in ("medicines", "symptoms"):
        return False
    taken, rest = how_taken(chunk)
    if _strip_filler(rest) or not any(taken.values()):
        return False
    keys = taken if previous.section == "medicines" else ("duration",)
    added = False
    for key in keys:
        if taken[key] and not previous.values.get(key):
            previous.values[key] = taken[key]
            added = True
    if added:
        previous.source = f"{previous.source}, {chunk}"
    return added


def parse_text(text: str, hints: Hints) -> list[Suggestion]:
    """Dictated or typed text, as suggested parts of a visit."""
    lexicon = Lexicon(hints)
    found: list[Suggestion] = []
    unplaced: list[str] = []
    for chunk in _chunks(text, lexicon):
        if _continues(chunk, found[-1] if found else None):
            continue
        if PRECAUTION.match(chunk):
            found.append(
                Suggestion(section="precautions", values={"name": _sentence(chunk)}, source=chunk)
            )
            continue
        medicine = _medicine(chunk, lexicon)
        if medicine:
            found.append(medicine)
            continue
        tests = _tests(chunk, lexicon)
        if tests:
            found.extend(tests)
            continue
        procedure = lexicon.procedure(chunk)
        if procedure:
            found.append(
                Suggestion(
                    section="procedures", values={"name": procedure, "note": ""}, source=chunk
                )
            )
            continue
        symptoms, other = _symptoms(chunk, lexicon)
        found.extend(symptoms)
        unplaced.extend(other)
    if unplaced:
        # Nothing said is dropped: what wasn't recognised is offered as a note.
        words = ". ".join(_sentence(part) for part in unplaced)
        found.append(Suggestion(section="notes", values={"text": words}, source=words))
    return _unique(found)


def _unique(suggestions: list[Suggestion]) -> list[Suggestion]:
    seen, kept = set(), []
    for suggestion in suggestions:
        key = (suggestion.section, tuple(sorted(suggestion.values.items())))
        if key not in seen:
            seen.add(key)
            kept.append(suggestion)
    return kept


# ------------------------------------------------------ scanned documents

_MONTHS = {
    name: number
    for number, name in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}
_MONTH = "|".join(_MONTHS)
DATES = [
    # Day first, as written in India: 14/03/2024, 14-3-24, 14.03.2024
    (re.compile(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?!\d)"), "dmy"),
    (re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"), "ymd"),
    (
        re.compile(
            rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?[\s-]+({_MONTH})[a-z]*\.?,?[\s-]+(\d{{4}})",
            re.IGNORECASE,
        ),
        "dMy",
    ),
    (
        re.compile(
            rf"\b({_MONTH})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", re.IGNORECASE
        ),
        "Mdy",
    ),
]
_NOT_THE_DATE = re.compile(r"\b(?:dob|d\.o\.b|birth|born|valid|expiry|exp)\b", re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:\(?\d{1,2}[.)]|[-•*·–]|rx\b[.:]?)\s*", re.IGNORECASE)
_LABELS = [
    (
        re.compile(r"^(?:c/o|chief\s+complaints?|complaints?|symptoms?)\s*[:\-–]\s*", re.I),
        "symptoms",
    ),
    (
        re.compile(r"^(?:provisional\s+diagnosis|diagnosis|dx|impression|imp)\s*[:\-–]\s*", re.I),
        "notes",
    ),
    (
        re.compile(r"^(?:advice|advised|adv|investigations?|inv|tests?)\s*[:\-–]\s*", re.I),
        "advice",
    ),
]  # fmt: skip
RESULT = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9 .,/()%+'-]{1,58}?)\s*[:=]?\s+"
    r"(?P<value>[<>]?\s?\d+(?:[.,]\d+)?)(?![\d/-])\s*(?P<rest>.*)$"
)
_NOT_A_RESULT = re.compile(
    r"\b(?:age|date|time|phone|mobile|mob|page|reg|regn|id|no|pin|patient|name|ref|sample|"
    r"collected|reported|received|lab|bill|uhid|sex|gender|dr|road|street|floor|sector)\b",
    re.IGNORECASE,
)
MAX_FROM_DOCUMENT = 80


def _date_in(line: str, today: date) -> date | None:
    for pattern, order in DATES:
        match = pattern.search(line)
        if not match:
            continue
        a, b, c = match.groups()
        try:
            if order == "dmy":
                year = int(c) + 2000 if len(c) == 2 else int(c)
                found = date(year, int(b), int(a))
            elif order == "ymd":
                found = date(int(a), int(b), int(c))
            elif order == "dMy":
                found = date(int(c), _MONTHS[b[:3].lower()], int(a))
            else:
                found = date(int(c), _MONTHS[a[:3].lower()], int(b))
        except ValueError:
            continue
        if date(1990, 1, 1) <= found <= today:
            return found
    return None


def find_date(lines: list[str], today: date | None = None) -> tuple[date, str] | None:
    """The document's date: from a line that says "date" if there is one, else the first."""
    today = today or date.today()
    first = None
    for line in lines:
        if _NOT_THE_DATE.search(line):
            continue
        found = _date_in(line, today)
        if found and re.search(r"\bdate\b|\bdt\b|दिनांक", line, re.IGNORECASE):
            return found, line
        first = first or (found and (found, line))
    return first or None


def _results(lines: list[str]) -> list[Suggestion]:
    """Lines of a report that read as a name and a number: "Haemoglobin 11.2 g/dL 13-17"."""
    found = []
    for line in lines:
        match = RESULT.match(line)
        if not match:
            continue
        name = match.group("name").strip(" .:-")
        if len(re.findall(r"[A-Za-z]", name)) < 3 or _NOT_A_RESULT.search(name):
            continue
        value = match.group("value").replace(" ", "")
        text = " ".join(f"{value} {match.group('rest')}".split())[:120]
        found.append(
            Suggestion(section="results", values={"name": name, "text": text}, source=line)
        )
    return found


def _advice(rest: str, line: str, lexicon: Lexicon) -> list[Suggestion]:
    found = []
    for part in re.split(r"[,;]|\s+(?:and|&)\s+", rest):
        part = part.strip(" .:-")
        if not part:
            continue
        test = lexicon.test(part) or (_sentence(part) if TEST_WORD.search(part) else None)
        if test:
            found.append(
                Suggestion(section="tests", values={"name": test, "note": ""}, source=line)
            )
        elif PRECAUTION.match(part):
            found.append(
                Suggestion(section="precautions", values={"name": _sentence(part)}, source=line)
            )
    return found


def parse_document(text: str, kind: str, hints: Hints) -> list[Suggestion]:
    """What is recognised in a scanned document's text. `kind` is prescription,
    report or other, as the clinic said when adding it."""
    lexicon = Lexicon(hints)
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    found: list[Suggestion] = []
    dated = find_date(lines)
    if dated:
        found.append(
            Suggestion(section="date", values={"date": dated[0].isoformat()}, source=dated[1])
        )
    if kind == "report":
        found.extend(_results(lines))
        return _unique(found)[:MAX_FROM_DOCUMENT]
    for line in lines:
        body = _BULLET.sub("", line)
        label = next(((p, what) for p, what in _LABELS if p.match(body)), None)
        if label:
            rest = body[label[0].match(body).end() :]
            if label[1] == "symptoms":
                found.extend(
                    s
                    for chunk in _chunks(rest, lexicon)
                    for s in _symptoms(chunk, lexicon, labelled=True)[0]
                )
            elif label[1] == "notes" and rest.strip():
                found.append(
                    Suggestion(
                        section="notes", values={"text": f"Diagnosis: {rest.strip()}"}, source=line
                    )
                )
            else:
                found.extend(_advice(rest, line, lexicon))
            continue
        medicine = _medicine(body, lexicon)
        if medicine:
            medicine.source = line
            found.append(medicine)
        elif PRECAUTION.match(body):
            # Advice written on its own line, e.g. "Less salt, daily walk".
            for part in re.split(r"[,;]|\s+(?:and|&)\s+", body):
                part = part.strip(" .:-")
                if part and PRECAUTION.match(part):
                    found.append(
                        Suggestion(
                            section="precautions", values={"name": _sentence(part)}, source=line
                        )
                    )
    return _unique(found)[:MAX_FROM_DOCUMENT]
