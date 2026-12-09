"""Turn raw Trade Republic timeline events into :class:`Transaction` objects.

Trade Republic's API is unofficial and undocumented. Event types change over
time, so the mapping below matches on substrings and falls back to
``TransactionKind.OTHER`` instead of failing.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from .models import Transaction, TransactionKind

LOCAL_TZ = ZoneInfo("Europe/Vienna")

# Statuses that mean no money actually moved.
SKIP_STATUSES = {"CANCELED", "CANCELLED", "FAILED", "REJECTED", "PENDING_CANCELLATION"}

# Ordered: first match wins. Matched case-insensitively against eventType.
_KIND_PATTERNS: list[tuple[str, TransactionKind]] = [
    ("card_refund", TransactionKind.CARD_REFUND),
    ("card_", TransactionKind.CARD_PAYMENT),
    ("direct_debit", TransactionKind.DIRECT_DEBIT),
    ("savingsplan", TransactionKind.SAVINGS_PLAN),
    ("savings_plan", TransactionKind.SAVINGS_PLAN),
    ("saveback", TransactionKind.SAVINGS_PLAN),
    ("spare_change", TransactionKind.SAVINGS_PLAN),
    ("interest", TransactionKind.INTEREST),
    ("tax", TransactionKind.TAX),
    ("dividend", TransactionKind.DIVIDEND),
    ("corporate_action", TransactionKind.DIVIDEND),
    ("credit", TransactionKind.DIVIDEND),
    ("trade", TransactionKind.TRADE),
    ("order_executed", TransactionKind.TRADE),
    ("fee", TransactionKind.FEE),
    ("incoming", TransactionKind.TRANSFER_IN),
    ("inbound", TransactionKind.TRANSFER_IN),
    ("outgoing", TransactionKind.TRANSFER_OUT),
    ("outbound", TransactionKind.TRANSFER_OUT),
    ("transfer", TransactionKind.TRANSFER_OUT),
]

IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?\b")


def classify(event_type: str, amount: Decimal) -> TransactionKind:
    et = (event_type or "").lower()
    for pattern, kind in _KIND_PATTERNS:
        if pattern in et:
            if kind is TransactionKind.TRANSFER_OUT and amount > 0:
                return TransactionKind.TRANSFER_IN
            if kind is TransactionKind.DIRECT_DEBIT and amount > 0:
                return TransactionKind.TRANSFER_IN
            return kind
    return TransactionKind.OTHER


def parse_amount(amount: Any) -> tuple[Decimal, str]:
    """Parse ``{"value": -12.5, "currency": "EUR"}`` (or a bare number)."""
    if isinstance(amount, dict):
        value, currency = amount.get("value"), amount.get("currency") or "EUR"
    else:
        value, currency = amount, "EUR"
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise ValueError(f"unparseable amount: {amount!r}") from None
    return dec.quantize(Decimal("0.01")), currency


def parse_timestamp(ts: str) -> dt.date:
    """TR timestamps look like ``2026-11-02T16:34:12.345+0000``."""
    ts = ts.strip()
    if ts.endswith("Z"):
        ts = ts[:-1] + "+0000"
    # Python < 3.12 needs a colon in the offset for fromisoformat.
    m = re.match(r"(.*[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?)([+-]\d{2}):?(\d{2})$", ts)
    if m:
        ts = f"{m.group(1)}{m.group(2)}:{m.group(3)}"
    parsed = dt.datetime.fromisoformat(ts)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(LOCAL_TZ).date()


def _walk(obj: Any) -> Iterable[dict]:
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def _text_of(detail: Any) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        for key in ("text", "value", "title"):
            v = detail.get(key)
            if isinstance(v, str):
                return v
    return ""


def find_detail(details: dict | None, *titles: str) -> str:
    """Find a value in a timelineDetailV2 response by its row title."""
    if not details:
        return ""
    wanted = {t.lower() for t in titles}
    for node in _walk(details):
        title = node.get("title")
        if isinstance(title, str) and title.strip().lower() in wanted and "detail" in node:
            text = _text_of(node["detail"])
            if text:
                return text.strip()
    return ""


def find_iban(details: dict | None) -> str:
    value = find_detail(details, "IBAN")
    if value:
        return value.replace(" ", "").upper()
    # Fall back to scanning every string for something IBAN-shaped.
    for node in _walk(details or {}):
        for v in node.values():
            if isinstance(v, str):
                m = IBAN_RE.search(v.upper())
                if m:
                    return m.group(0).replace(" ", "")
    return ""


def normalize_event(
    event: dict[str, Any],
    details: dict | None = None,
    account: str = "",
) -> Transaction | None:
    """Convert one timeline event. Returns ``None`` for events without money movement."""
    status = str(event.get("status") or "EXECUTED").upper()
    if status in SKIP_STATUSES:
        return None
    if event.get("amount") in (None, {}):
        return None  # informational entries (e.g. "card verified")
    amount, currency = parse_amount(event["amount"])
    if amount == 0:
        return None

    event_type = str(event.get("eventType") or "")
    kind = classify(event_type, amount)
    title = str(event.get("title") or "").strip()
    subtitle = str(event.get("subtitle") or "").strip()

    reference = find_detail(details, "Verwendungszweck", "Referenz", "Reference", "Zahlungsreferenz")
    description = " | ".join(x for x in (subtitle, reference) if x)

    account_ref = account or str(event.get("cashAccountNumber") or event.get("accountId") or "")

    return Transaction(
        id=str(event["id"]),
        booking_date=parse_timestamp(str(event["timestamp"])),
        amount=amount,
        currency=currency,
        counterparty=title,
        description=description,
        kind=kind,
        account=account_ref,
        counterparty_iban=find_iban(details) if kind in (
            TransactionKind.TRANSFER_IN,
            TransactionKind.TRANSFER_OUT,
            TransactionKind.DIRECT_DEBIT,
        ) else "",
        status=status,
        raw={"event": event, "details": details} if details else {"event": event},
    )
