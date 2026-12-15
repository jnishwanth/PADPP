from datetime import date

import pytest

from padpp.values.dates import parse_date


@pytest.mark.parametrize(
    "text,want",
    [
        ("15-11-2026", date(2026, 11, 15)),
        ("05/04/26", date(2026, 4, 5)),
        ("14 Oct 2026", date(2026, 10, 14)),
        ("14th day of October 2026", date(2026, 10, 14)),
        ("2026-10-01", date(2026, 10, 1)),
        ("31-02-2026", None),
        # The formats the fake documents print.
        ("24th day of March 2026", date(2026, 3, 24)),
        ("1st day of January 2026", date(2026, 1, 1)),
        ("2nd day of February 2026", date(2026, 2, 2)),
        ("3rd day of May 2026", date(2026, 5, 3)),
        ("01/10/2026", date(2026, 10, 1)),
        ("17-05-2026", date(2026, 5, 17)),
        # Day first, never month first, when both could be a month.
        ("03/04/2026", date(2026, 4, 3)),
        ("12/11/2026", date(2026, 11, 12)),
        ("13/01/2026", date(2026, 1, 13)),
        ("01/13/2026", None),
        # Other spellings.
        ("14-Oct-2026", date(2026, 10, 14)),
        ("14 October, 2026", date(2026, 10, 14)),
        ("14 oct. 2026", date(2026, 10, 14)),
        ("14 SEPT 2026", date(2026, 9, 14)),
        ("October 14, 2026", date(2026, 10, 14)),
        ("15.11.2026", date(2026, 11, 15)),
        ("२४-०३-२०२६", date(2026, 3, 24)),
        ("  15-11-2026  ", date(2026, 11, 15)),
        ("29-02-2028", date(2028, 2, 29)),
        ("05/04/85", date(1985, 4, 5)),
        # Not one date.
        ("", None),
        ("N/A", None),
        ("29-02-2026", None),
        ("00-01-2026", None),
        ("15-11", None),
        ("15-11-202", None),
        ("15-11-20266", None),
        ("17-05-2026 - 17-06-2026", None),
        ("15 Smarch 2026", None),
        ("15 Oct Nov 2026", None),
        ("2026-13-01", None),
        ("2026-10-01 extra", None),
    ],
)
def test_parse_date_is_day_first(text, want):
    assert parse_date(text) == want
