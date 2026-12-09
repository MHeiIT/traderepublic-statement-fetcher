from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from enum import Enum
from typing import Any


class TransactionKind(str, Enum):
    CARD_PAYMENT = "card_payment"
    CARD_REFUND = "card_refund"
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"
    DIRECT_DEBIT = "direct_debit"
    INTEREST = "interest"
    DIVIDEND = "dividend"
    TAX = "tax"
    TRADE = "trade"
    SAVINGS_PLAN = "savings_plan"
    FEE = "fee"
    OTHER = "other"


@dataclass(frozen=True)
class Transaction:
    """One booked cash movement, in a bank-independent format.

    ``id`` is the bank's own identifier and is stable across fetches, so it
    can be used to de-duplicate.
    """

    id: str
    booking_date: dt.date
    amount: Decimal  # negative = money leaving the account
    currency: str
    counterparty: str
    description: str
    kind: TransactionKind
    account: str = ""  # account the transaction belongs to (IBAN or label)
    counterparty_iban: str = ""
    status: str = "EXECUTED"
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        d = asdict(self)
        d["booking_date"] = self.booking_date.isoformat()
        d["amount"] = str(self.amount)
        d["kind"] = self.kind.value
        if not include_raw:
            d.pop("raw")
        return d
