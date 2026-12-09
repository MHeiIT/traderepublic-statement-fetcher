import datetime as dt
import io
import json
from decimal import Decimal
from pathlib import Path

import pytest

from tr_fetcher import (
    LoginRequired,
    TRSession,
    TransactionKind,
    normalize_event,
    read_csv,
    to_csv,
    to_json,
)
from tr_fetcher.cli import last_month
from tr_fetcher.normalize import classify, parse_timestamp

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "timeline.json").read_text())


class FakeApi:
    """Mimics the parts of pytr.api.TradeRepublicApi that TRSession uses."""

    def __init__(self, session_valid=True):
        self.session_valid = session_valid
        self.completed_code = None
        self._queue = []
        self._next = 0
        self.detail_requests = []

    def resume_websession(self):
        return self.session_valid

    def inititate_weblogin(self):
        return 30

    def complete_weblogin(self, code):
        self.completed_code = code
        self.session_valid = True

    async def _sub(self, response):
        self._next += 1
        # an unrelated message first, to check that we match by subscription id
        self._queue.append((999, {}, {"noise": True}))
        self._queue.append((self._next, {}, response))
        return self._next

    async def timeline_transactions(self, after=None):
        page = {None: 0, "c1": 1}.get(after)
        resp = FIXTURE["pages"][page] if page is not None else {"items": [], "cursors": {}}
        return await self._sub(resp)

    async def timeline_detail_v2(self, event_id):
        self.detail_requests.append(event_id)
        return await self._sub(FIXTURE["details"].get(event_id, {}))

    async def recv(self):
        return self._queue.pop(0)

    async def unsubscribe(self, sub_id):
        pass


def make_session(tmp_path, api):
    return TRSession("+43 660 1234567", "0000", tmp_path, api_factory=lambda *a: api)


def test_timestamp_is_converted_to_vienna_date():
    # 23:30 UTC on Nov 30 is already Dec 1 in Vienna (UTC+1)
    assert parse_timestamp("2026-11-30T23:30:00.000+0000") == dt.date(2026, 12, 1)
    assert parse_timestamp("2026-11-30T12:00:00Z") == dt.date(2026, 11, 30)


@pytest.mark.parametrize(
    "event_type,amount,kind",
    [
        ("card_successful_transaction", "-5", TransactionKind.CARD_PAYMENT),
        ("card_refund", "5", TransactionKind.CARD_REFUND),
        ("INCOMING_TRANSFER_DELEGATION", "5", TransactionKind.TRANSFER_IN),
        ("OUTGOING_TRANSFER", "-5", TransactionKind.TRANSFER_OUT),
        ("PAYMENT_OUTBOUND_SEPA_DIRECT_DEBIT", "-5", TransactionKind.DIRECT_DEBIT),
        ("INTEREST_PAYOUT", "5", TransactionKind.INTEREST),
        ("SAVINGS_PLAN_EXECUTED", "-5", TransactionKind.SAVINGS_PLAN),
        ("TRADE_INVOICE", "-5", TransactionKind.TRADE),
        ("something_new", "-5", TransactionKind.OTHER),
    ],
)
def test_classify(event_type, amount, kind):
    assert classify(event_type, Decimal(amount)) is kind


def test_normalize_skips_cancelled_and_amountless():
    items = FIXTURE["pages"][0]["items"]
    assert normalize_event(items[2]) is None  # canceled
    assert normalize_event(items[3]) is None  # no amount


def test_normalize_with_details():
    item = FIXTURE["pages"][0]["items"][1]
    tx = normalize_event(item, FIXTURE["details"]["e2"], account="joint")
    assert tx.amount == Decimal("1500.00")
    assert tx.kind is TransactionKind.TRANSFER_IN
    assert tx.counterparty_iban == "AT263834700003047339"
    assert "Miete + Budget" in tx.description
    assert tx.account == "joint"


def test_fetch_paginates_and_stops_at_since(tmp_path):
    api = FakeApi()
    s = make_session(tmp_path, api)
    txs = s.fetch(since=dt.date(2026, 11, 1), until=dt.date(2026, 11, 30))
    ids = [t.id for t in txs]
    # e1 is after 'until' (Dec 1), e3/e4 have no money movement, e7 is before 'since'
    assert ids == ["e5", "e6"]
    assert api.detail_requests == ["e5"]  # only transfers/debits get details


def test_fetch_requires_login(tmp_path):
    s = make_session(tmp_path, FakeApi(session_valid=False))
    with pytest.raises(LoginRequired):
        s.fetch()


def test_login_flow_uses_code_provider(tmp_path):
    api = FakeApi(session_valid=False)
    s = make_session(tmp_path, api)
    seen = {}
    s.login(lambda countdown: seen.setdefault("countdown", countdown) and "1234")
    assert seen["countdown"] == 30
    assert api.completed_code == "1234"
    assert len(s.fetch()) == 5  # all money movements across both pages


def test_bad_code_is_rejected(tmp_path):
    s = make_session(tmp_path, FakeApi(session_valid=False))
    with pytest.raises(ValueError):
        s.complete_login("12a4")


def test_csv_roundtrip(tmp_path):
    s = make_session(tmp_path, FakeApi())
    txs = s.fetch()
    text = to_csv(txs)
    back = read_csv(io.StringIO(text))
    assert back == txs
    assert json.loads(to_json(txs))[0]["amount"] == "-23.45"


def test_last_month():
    assert last_month(dt.date(2026, 1, 1)) == (dt.date(2025, 12, 1), dt.date(2025, 12, 31))
    assert last_month(dt.date(2026, 3, 15)) == (dt.date(2026, 2, 1), dt.date(2026, 2, 28))
