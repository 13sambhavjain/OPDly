"""The built-in provider: patterns, with no model behind them.

It reads a PDF's own text, or a photo's text through Tesseract when that is
installed, and looks for what it recognises: names on the clinic's lists,
durations, doses, dates. It is quick, free, and nothing leaves the machine. It
misses whatever isn't phrased the way it expects, so it is the baseline other
providers are measured against (D-0004).
"""

from .. import parsing, reading
from ..schemas import Hints, Suggestion


class RulesProvider:
    name = "rules"

    def from_text(self, text: str, hints: Hints) -> list[Suggestion]:
        return parsing.parse_text(text, hints)

    def from_file(
        self, data: bytes, content_type: str, kind: str, hints: Hints
    ) -> list[Suggestion]:
        return parsing.parse_document(reading.text_of(data, content_type), kind, hints)
