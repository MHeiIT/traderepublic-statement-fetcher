"""Login and data access for one Trade Republic account holder.

The actual protocol work is done by `pytr <https://github.com/pytr-org/pytr>`_.
This module wraps it in a small API that suits unattended use:

* :meth:`TRSession.resume` re-uses saved session cookies (no phone needed).
* :meth:`TRSession.start_login` / :meth:`TRSession.complete_login` perform the
  two-step web login. Trade Republic sends a 4-digit code to the phone app;
  the caller decides how to collect it (terminal prompt, web form, ...).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from pathlib import Path
from typing import Any, Callable

from .models import Transaction, TransactionKind
from .normalize import normalize_event, parse_timestamp

log = logging.getLogger(__name__)

DETAIL_KINDS = {
    TransactionKind.TRANSFER_IN,
    TransactionKind.TRANSFER_OUT,
    TransactionKind.DIRECT_DEBIT,
    TransactionKind.OTHER,
}


class LoginRequired(RuntimeError):
    """Saved session is missing or expired; a new login with 2FA code is needed."""


def _default_api_factory(phone: str, pin: str, cookies_file: Path, locale: str) -> Any:
    try:
        from pytr.api import TradeRepublicApi  # type: ignore
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError("pytr is not installed: pip install pytr") from exc
    return TradeRepublicApi(
        phone_no=phone,
        pin=pin,
        locale=locale,
        save_cookies=True,
        cookies_file=str(cookies_file),
    )


class TRSession:
    def __init__(
        self,
        phone: str,
        pin: str,
        session_dir: str | Path,
        locale: str = "de",
        api_factory: Callable[[str, str, Path, str], Any] | None = None,
    ) -> None:
        self.phone = phone
        self.session_dir = Path(session_dir)
        self.session_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c for c in phone if c.isalnum())
        self.cookies_file = self.session_dir / f"{safe}.cookies.txt"
        factory = api_factory or _default_api_factory
        self.api = factory(phone, pin, self.cookies_file, locale)
        self._logged_in = False

    # ---- login -----------------------------------------------------------
    def resume(self) -> bool:
        """Try to continue a saved session. Returns False if a new login is needed."""
        try:
            ok = bool(self.api.resume_websession())
        except Exception as exc:  # pytr raises on expired cookies in some versions
            log.info("resume failed: %s", exc)
            ok = False
        self._logged_in = ok
        return ok

    def start_login(self) -> int:
        """Ask Trade Republic to send a code to the phone. Returns seconds until it expires."""
        # pytr spells this method "inititate_weblogin"; accept a fixed spelling too.
        start = getattr(self.api, "inititate_weblogin", None) or getattr(self.api, "initiate_weblogin")
        countdown = start()
        try:
            return int(countdown)
        except (TypeError, ValueError):
            return 60

    def complete_login(self, code: str) -> None:
        code = code.strip()
        if not (code.isdigit() and len(code) == 4):
            raise ValueError("the code from the Trade Republic app has 4 digits")
        self.api.complete_weblogin(code)
        self._logged_in = True

    def login(self, code_provider: Callable[[int], str]) -> None:
        """Resume if possible, otherwise do a full login using ``code_provider``."""
        if self.resume():
            return
        countdown = self.start_login()
        self.complete_login(code_provider(countdown))

    # ---- data ------------------------------------------------------------
    def fetch(
        self,
        since: dt.date | None = None,
        until: dt.date | None = None,
        with_details: bool = True,
        account: str = "",
    ) -> list[Transaction]:
        if not self._logged_in and not self.resume():
            raise LoginRequired(f"Trade Republic login needed for {self.phone}")
        return asyncio.run(self._fetch(since, until, with_details, account))

    async def _request(self, subscribe) -> dict:
        sub_id = await subscribe()
        try:
            while True:
                received_id, _sub, response = await self.api.recv()
                if received_id == sub_id:
                    return response or {}
        finally:
            try:
                await self.api.unsubscribe(sub_id)
            except Exception:  # pragma: no cover - best effort
                pass

    async def _fetch(self, since, until, with_details, account) -> list[Transaction]:
        result: list[Transaction] = []
        cursor = None
        done = False
        while not done:
            page = await self._request(lambda: self.api.timeline_transactions(after=cursor))
            items = page.get("items") or []
            for item in items:
                try:
                    day = parse_timestamp(str(item["timestamp"]))
                except (KeyError, ValueError):
                    continue
                if since and day < since:
                    done = True  # timeline is newest-first
                    break
                if until and day > until:
                    continue
                tx = normalize_event(item, account=account)
                if tx is None:
                    continue
                if with_details and tx.kind in DETAIL_KINDS:
                    try:
                        details = await self._request(
                            lambda: self.api.timeline_detail_v2(item["id"])
                        )
                        tx = normalize_event(item, details, account=account) or tx
                    except Exception as exc:
                        log.warning("details for %s failed: %s", item.get("id"), exc)
                result.append(tx)
            cursor = (page.get("cursors") or {}).get("after")
            if not cursor or not items:
                break
        return result
