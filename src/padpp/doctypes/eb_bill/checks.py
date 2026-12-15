"""Checks that a bill's numbers agree with each other. Each returns issues, never raises."""

from decimal import Decimal

from padpp.models import Field, Issue

# Both boards round the total to a whole rupee, so the sum of the lines may differ by this much.
ROUNDING = Decimal("1.00")
# Everything that adds up to the total. Subsidy is negative, and the last three may be absent.
CHARGES = (
    "fixed_charges",
    "energy_charges",
    "taxes",
    "other_charges",
    "subsidy",
    "arrears",
)


def check_bill(fields: dict[str, Field]) -> list[Issue]:
    return [*_units(fields), *_total(fields), *_dates(fields)]


def _value(fields: dict[str, Field], name: str):
    field = fields.get(name)
    return None if field is None else field.value


def _units(fields: dict[str, Field]) -> list[Issue]:
    previous, current, units = (
        _value(fields, n) for n in ("previous_reading", "current_reading", "units_consumed")
    )
    if previous is None or current is None:
        return []
    if current < previous:
        # A replaced meter starts again from a low number. Odd, not wrong.
        return [Issue("meter_went_backwards", ("previous_reading", "current_reading"))]
    if units is not None and current - previous != units:
        return [Issue("units_mismatch", ("units_consumed", "previous_reading", "current_reading"))]
    return []


def _total(fields: dict[str, Field]) -> list[Issue]:
    total = _value(fields, "total_amount")
    present = [n for n in CHARGES if _value(fields, n) is not None]
    if total is None or not present:
        return []
    added = sum((Decimal(str(_value(fields, n))) for n in present), Decimal(0))
    if abs(added - Decimal(str(total))) > ROUNDING:
        return [Issue("total_mismatch", (*present, "total_amount"))]
    return []


def _dates(fields: dict[str, Field]) -> list[Issue]:
    issues = []
    billed, due = _value(fields, "bill_date"), _value(fields, "due_date")
    if billed is not None and due is not None and due < billed:
        issues.append(Issue("due_date_before_bill_date", ("due_date", "bill_date")))
    start, end = _value(fields, "billing_period_start"), _value(fields, "billing_period_end")
    if start is not None and end is not None and start > end:
        issues.append(
            Issue("billing_period_reversed", ("billing_period_start", "billing_period_end"))
        )
    return issues
