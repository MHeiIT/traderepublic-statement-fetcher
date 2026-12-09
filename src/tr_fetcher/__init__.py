"""Unofficial Trade Republic statement fetcher.

Not affiliated with Trade Republic Bank GmbH.
"""

from .models import Transaction, TransactionKind
from .normalize import normalize_event
from .export import to_csv, to_json, read_csv, CSV_COLUMNS
from .session import TRSession, LoginRequired

__all__ = [
    "Transaction",
    "TransactionKind",
    "normalize_event",
    "to_csv",
    "to_json",
    "read_csv",
    "CSV_COLUMNS",
    "TRSession",
    "LoginRequired",
]

__version__ = "0.1.0"
