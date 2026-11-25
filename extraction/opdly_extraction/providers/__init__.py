"""Providers: the different ways of reading a job, behind one interface (D-0004).

A provider is given text, or a file, and the clinic's hints, and returns
suggestions. Adding one (a local model, an external service) means writing a
class with these two methods and listing it in PROVIDERS. Each can then be
measured on the same documents.
"""

from typing import Protocol

from ..schemas import Hints, Suggestion


class Unreadable(Exception):
    """This provider can't read this job. The message is shown on the screen."""


class Provider(Protocol):
    name: str

    def from_text(self, text: str, hints: Hints) -> list[Suggestion]:
        """Dictated or typed text, turned into parts of a visit."""
        ...

    def from_file(
        self, data: bytes, content_type: str, kind: str, hints: Hints
    ) -> list[Suggestion]:
        """A scanned document. Raises Unreadable when it can't be read."""
        ...


def get(name: str) -> Provider:
    from .rules import RulesProvider

    providers = {"rules": RulesProvider}
    if name not in providers:
        raise ValueError(f"Unknown provider {name!r}. Known: {', '.join(sorted(providers))}.")
    return providers[name]()
