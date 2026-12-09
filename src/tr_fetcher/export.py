from __future__ import annotations

import csv
import datetime as dt
import io
import json
from decimal import Decimal
from typing import Iterable, TextIO

from .models import Transaction, TransactionKind

CSV_COLUMNS = [
    "id",
    "booking_date",
    "amount",
    "currency",
    "counterparty",
    "counterparty_iban",
    "description",
    "kind",
    "account",
    "status",
]


def to_csv(transactions: Iterable[Transaction], out: TextIO | None = None) -> str:
    """Write transactions as CSV (comma separated, UTF-8, ISO dates, dot decimals)."""
    buf = out or io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for t in transactions:
        writer.writerow(t.to_dict())
    return buf.getvalue() if out is None else ""


def to_json(transactions: Iterable[Transaction], include_raw: bool = False) -> str:
    return json.dumps(
        [t.to_dict(include_raw=include_raw) for t in transactions],
        ensure_ascii=False,
        indent=2,
    )


def read_csv(src: TextIO) -> list[Transaction]:
    """Read a CSV written by :func:`to_csv` back into transactions."""
    result = []
    for row in csv.DictReader(src):
        result.append(
            Transaction(
                id=row["id"],
                booking_date=dt.date.fromisoformat(row["booking_date"]),
                amount=Decimal(row["amount"]),
                currency=row.get("currency") or "EUR",
                counterparty=row.get("counterparty", ""),
                description=row.get("description", ""),
                kind=TransactionKind(row.get("kind") or "other"),
                account=row.get("account", ""),
                counterparty_iban=row.get("counterparty_iban", ""),
                status=row.get("status") or "EXECUTED",
            )
        )
    return result
