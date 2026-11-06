"""Units a number can be recorded in, and converting between them (D-0009).

A field can offer several units only when OPDly knows how to convert between
them, so that a dose rule can compare values recorded in different units. A
field with a single unit can use any unit, such as "/min" or "%".
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Unit:
    """A unit of one kind of quantity: value in the kind's base unit = value * scale + offset."""

    kind: str
    scale: float
    offset: float = 0.0


UNITS: dict[str, Unit] = {
    "°C": Unit("temperature", 1),
    "°F": Unit("temperature", 5 / 9, -32 * 5 / 9),
    "kg": Unit("mass", 1),
    "g": Unit("mass", 0.001),
    "lb": Unit("mass", 0.45359237),
    "cm": Unit("length", 1),
    "m": Unit("length", 100),
    "in": Unit("length", 2.54),
}


def convertible(a: str, b: str) -> bool:
    return a == b or (a in UNITS and b in UNITS and UNITS[a].kind == UNITS[b].kind)


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """The same quantity in another unit. Raises ValueError for units that don't convert."""
    if from_unit == to_unit:
        return value
    if not convertible(from_unit, to_unit):
        raise ValueError(f"can't convert {from_unit} to {to_unit}")
    source, target = UNITS[from_unit], UNITS[to_unit]
    base = value * source.scale + source.offset
    return (base - target.offset) / target.scale
