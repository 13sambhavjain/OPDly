from datetime import datetime
from decimal import Decimal
from typing import Literal

from ninja import Field, Schema

PAISE = Decimal("0.01")


def money(amount: Decimal) -> Decimal:
    """Rupees with two decimals, however the amount was typed or stored."""
    return Decimal(amount).quantize(PAISE)


class BillLineOut(Schema):
    kind: Literal["consultation", "medicine", "procedure", "test"]
    name: str
    price: Decimal


class BillOut(Schema):
    lines: list[BillLineOut]
    # Rows of the visit that aren't on the bill: typed by hand, or without a price on the list.
    unpriced: list[str]
    # What the lines add up to.
    calculated: Decimal
    # What the patient pays: the calculated total, unless someone changed it,
    # or it was fixed by locking it or collecting the cash.
    total: Decimal
    # Who typed the total in place of the calculated one, or empty.
    changed_by: str
    locked: bool
    locked_by: str
    locked_at: datetime | None
    collected: bool
    collected_by: str
    collected_at: datetime | None
    # What the logged-in user may do with this bill.
    can_change: bool
    can_lock: bool
    can_collect: bool


class TotalIn(Schema):
    # None goes back to the calculated total.
    amount: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


class LockIn(Schema):
    locked: bool


class CollectedIn(Schema):
    collected: bool
