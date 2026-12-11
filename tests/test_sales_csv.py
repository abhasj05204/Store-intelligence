"""CSV parser tests, independent of the database."""

import pytest

from services.api.src.app.sales_csv import parse_sales_csv

HEADER = b"external_id,occurred_at,amount_inr,kind\n"
STAMP = b"2026-12-10T09:30:00+05:30"


def test_exact_rupee_to_paise_and_refund():
    records = parse_sales_csv(
        HEADER + b"a," + STAMP + b",199.99,sale\n" + b"b," + STAMP + b",-50.00,refund\n"
    )
    assert [r.amount_minor for r in records] == [19999, -5000]


@pytest.mark.parametrize(
    "row",
    [
        b"a,2026-12-10T09:30:00,10,sale\n",
        b"a," + STAMP + b",1.001,sale\n",
        b"a," + STAMP + b",-10,sale\n",
        b"a," + STAMP + b",10,refund\n",
        b"a," + STAMP + b",1e5,sale\n",
        b"a," + STAMP + b",10,sale,extra\n",
        b"a," + STAMP + b",10\n",
        b"a," + STAMP + b",10,void\n",
    ],
)
def test_invalid_csv_rows_fail_atomically(row):
    with pytest.raises(ValueError):
        parse_sales_csv(HEADER + row)


def test_wrong_header_empty_and_size_limit():
    for value in (b"other,header\na,b\n", HEADER, b"x" * (256 * 1024 + 1)):
        with pytest.raises(ValueError):
            parse_sales_csv(value)
