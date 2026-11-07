"""Working out a visit's bill (requirements §7, D-0014)."""

from decimal import Decimal

from django.utils import timezone

from accounts.models import Role, User
from accounts.permissions import can_see_cost
from visits.models import Order, Visit

from .models import Bill
from .schemas import BillLineOut, BillOut, money

# Which list each kind of row is priced from.
PRICED = {
    Order.Kind.MEDICINE: "drug",
    Order.Kind.PROCEDURE: "procedure",
    Order.Kind.TEST: "lab_test",
}
# The order the lines appear in.
LINE_ORDER = (Order.Kind.MEDICINE, Order.Kind.PROCEDURE, Order.Kind.TEST)


class BillError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def priced_orders(visit: Visit):
    """The visit's rows that can be on the bill, with their list items."""
    return visit.orders.filter(kind__in=PRICED).select_related("drug", "procedure", "lab_test")


def _bill(visit: Visit) -> Bill | None:
    try:
        return visit.bill
    except Bill.DoesNotExist:
        return None


def _list_price(order: Order) -> Decimal | None:
    item = getattr(order, PRICED[order.kind])
    return item.price if item is not None else None


def line_price(visit: Visit, order: Order) -> Decimal | None:
    """The price copied when the visit was finished. Before that, the list's current price."""
    if order.price is not None:
        return order.price
    if visit.status == Visit.Status.COMPLETED:
        return None
    return _list_price(order)


def lines(visit: Visit, orders, clinic_settings) -> tuple[list[BillLineOut], list[str]]:
    """The bill's lines, and the names of rows left off it."""
    bill = _bill(visit)
    fee = (
        bill.consultation_fee
        if bill is not None and bill.prices_fixed_at is not None
        else clinic_settings.billing.consultation_fee
    )
    found = [BillLineOut(kind="consultation", name="Consultation", price=money(fee))] if fee else []
    unpriced = []
    for kind in LINE_ORDER:
        for order in (o for o in orders if o.kind == kind):
            price = line_price(visit, order)
            if price is None:
                unpriced.append(order.name)
            else:
                found.append(BillLineOut(kind=kind, name=order.name, price=money(price)))
    return found, unpriced


def bill_out(visit: Visit, user: User, orders=None) -> BillOut | None:
    """The bill as this user sees it, or None when they may not see costs."""
    if not can_see_cost(user):
        return None
    if orders is None:
        orders = list(priced_orders(visit))
    found, unpriced = lines(visit, orders, visit.clinic.get_settings())
    calculated = sum((line.price for line in found), Decimal(0))
    bill = _bill(visit) or Bill(visit=visit)
    doctor = user.has_role(Role.DOCTOR)
    name = lambda person: person.display_name if person else ""  # noqa: E731
    return BillOut(
        lines=found,
        unpriced=unpriced,
        calculated=money(calculated),
        total=money(bill.amount if bill.amount is not None else calculated),
        changed_by=name(bill.amount_by),
        locked=bill.locked_at is not None,
        locked_by=name(bill.locked_by),
        locked_at=bill.locked_at,
        collected=bill.collected_at is not None,
        collected_by=name(bill.collected_by),
        collected_at=bill.collected_at,
        can_change=bill.collected_at is None and (doctor or bill.locked_at is None),
        can_lock=doctor,
        can_collect=True,
    )


def _locked_bill(visit: Visit) -> Bill:
    """The visit's bill row, made if needed and locked until the request ends."""
    bill, _ = Bill.objects.select_for_update().get_or_create(
        visit=visit, defaults={"clinic_id": visit.clinic_id}
    )
    visit.bill = bill
    return bill


def _calculated(visit: Visit) -> Decimal:
    found, _ = lines(visit, list(priced_orders(visit)), visit.clinic.get_settings())
    return sum((line.price for line in found), Decimal(0))


def _settle(bill: Bill, visit: Visit):
    """The total stays fixed while it is typed, locked or collected. Otherwise it follows
    the lines."""
    fixed = bill.amount_by_id is not None or bill.locked_at or bill.collected_at
    if not fixed:
        bill.amount = None
    elif bill.amount is None:
        bill.amount = _calculated(visit)


def change_total(visit: Visit, user: User, amount: Decimal | None) -> None:
    """Type a total, or go back to the calculated one with None. Raises BillError."""
    if not can_see_cost(user):
        raise BillError(403, "You don't have permission to see the cost.")
    bill = _locked_bill(visit)
    if bill.collected_at is not None:
        raise BillError(409, "The cash is marked collected. Undo that first to change the total.")
    if bill.locked_at is not None and not user.has_role(Role.DOCTOR):
        raise BillError(403, "The doctor has locked the cost.")
    bill.amount = amount
    bill.amount_by = user if amount is not None else None
    _settle(bill, visit)
    bill.save()


def set_locked(visit: Visit, user: User, locked: bool) -> None:
    """Doctors only (checked by the endpoint)."""
    bill = _locked_bill(visit)
    if locked and bill.locked_at is None:
        bill.locked_at, bill.locked_by = timezone.now(), user
    elif not locked:
        bill.locked_at, bill.locked_by = None, None
    _settle(bill, visit)
    bill.save()


def set_collected(visit: Visit, user: User, collected: bool) -> None:
    if not can_see_cost(user):
        raise BillError(403, "You don't have permission to see the cost.")
    bill = _locked_bill(visit)
    if collected and bill.collected_at is None:
        bill.collected_at, bill.collected_by = timezone.now(), user
    elif not collected:
        bill.collected_at, bill.collected_by = None, None
    _settle(bill, visit)
    bill.save()


def fix_prices(visit: Visit, clinic_settings) -> None:
    """When the visit is finished: copy the list prices, so later changes to the list don't
    change this bill. Rows fixed at an earlier finish (before a reopen) keep their price."""
    for order in priced_orders(visit):
        if order.price is None:
            price = _list_price(order)
            if price is not None:
                order.price = price
                order.save(update_fields=["price", "updated_at"])
    bill, _ = Bill.objects.get_or_create(visit=visit, defaults={"clinic_id": visit.clinic_id})
    visit.bill = bill
    if bill.prices_fixed_at is None:
        bill.prices_fixed_at = timezone.now()
        bill.consultation_fee = clinic_settings.billing.consultation_fee
        bill.save(update_fields=["prices_fixed_at", "consultation_fee", "updated_at"])
