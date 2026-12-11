"""Strict UTF-8 POS CSV parsing; no floating-point currency conversions."""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal

from pydantic import ValidationError

from packages.contracts.src.contracts.business import SaleRecord

MAX_CSV_BYTES = 256 * 1024
MAX_CSV_ROWS = 500
COLUMNS = ["external_id", "occurred_at", "amount_inr", "kind"]
AMOUNT = re.compile(r"-?[0-9]{1,10}(?:\.[0-9]{1,2})?")


def parse_sales_csv(raw: bytes) -> list[SaleRecord]:
    if len(raw) > MAX_CSV_BYTES:
        raise ValueError("CSV exceeds 256 KiB")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if reader.fieldnames != COLUMNS:
            raise ValueError("CSV header must be: " + ",".join(COLUMNS))
        records: list[SaleRecord] = []
        for row in reader:
            if len(records) >= MAX_CSV_ROWS:
                raise ValueError("CSV exceeds 500 records")
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV line {reader.line_num}: incorrect column count")
            amount = row["amount_inr"]
            if not AMOUNT.fullmatch(amount):
                raise ValueError(f"CSV line {reader.line_num}: invalid INR amount")
            try:
                record = SaleRecord.model_validate(
                    {
                        "external_id": row["external_id"],
                        "occurred_at": row["occurred_at"],
                        "amount_minor": int(Decimal(amount) * 100),
                        "kind": row["kind"],
                    }
                )
            except ValidationError as exc:
                raise ValueError(f"CSV line {reader.line_num}: invalid transaction") from exc
            records.append(record)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("invalid UTF-8 CSV") from exc
    if not records:
        raise ValueError("CSV contains no transactions")
    return records
