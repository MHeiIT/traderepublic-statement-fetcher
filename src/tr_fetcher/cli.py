"""Command line interface: ``tr-fetch``.

Examples::

    export TR_PHONE=+43660... TR_PIN=1234
    tr-fetch login                       # one-time, asks for the code from the app
    tr-fetch fetch --since 2026-11-01 --until 2026-11-30 -o november.csv
    tr-fetch fetch --last-month --format json
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import logging
import os
import sys
from pathlib import Path

from .export import to_csv, to_json
from .session import LoginRequired, TRSession


def last_month(today: dt.date | None = None) -> tuple[dt.date, dt.date]:
    today = today or dt.date.today()
    first_this = today.replace(day=1)
    last_prev = first_this - dt.timedelta(days=1)
    return last_prev.replace(day=1), last_prev


def _session(args) -> TRSession:
    phone = args.phone or os.environ.get("TR_PHONE")
    if not phone:
        sys.exit("phone number missing: use --phone or TR_PHONE")
    pin = os.environ.get("TR_PIN") or getpass.getpass("Trade Republic PIN: ")
    return TRSession(phone, pin, args.session_dir)


def _prompt_code(countdown: int) -> str:
    return input(f"Code from the Trade Republic app (valid {countdown}s): ")


def cmd_login(args) -> int:
    s = _session(args)
    if s.resume():
        print("Saved session is still valid.")
        return 0
    s.login(_prompt_code)
    print(f"Logged in. Session saved in {s.cookies_file}")
    return 0


def cmd_fetch(args) -> int:
    if args.last_month:
        since, until = last_month()
    else:
        since = dt.date.fromisoformat(args.since) if args.since else None
        until = dt.date.fromisoformat(args.until) if args.until else None
    s = _session(args)
    try:
        if args.interactive:
            s.login(_prompt_code)
        txs = s.fetch(since=since, until=until, with_details=not args.no_details, account=args.account)
    except LoginRequired as exc:
        print(f"{exc}. Run 'tr-fetch login' first (or pass --interactive).", file=sys.stderr)
        return 2
    txs.sort(key=lambda t: (t.booking_date, t.id))
    text = to_json(txs, include_raw=args.raw) if args.format == "json" else to_csv(txs)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"{len(txs)} transactions written to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tr-fetch", description="Unofficial Trade Republic statement fetcher")
    p.add_argument("--phone", help="phone number incl. country code (or TR_PHONE)")
    p.add_argument("--session-dir", default=os.environ.get("TR_SESSION_DIR", ".tr-session"))
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("login", help="log in and save the session").set_defaults(func=cmd_login)

    f = sub.add_parser("fetch", help="fetch transactions")
    f.add_argument("--since", help="first booking date, YYYY-MM-DD")
    f.add_argument("--until", help="last booking date, YYYY-MM-DD")
    f.add_argument("--last-month", action="store_true", help="the whole previous calendar month")
    f.add_argument("--format", choices=["csv", "json"], default="csv")
    f.add_argument("-o", "--output", help="output file (default: stdout)")
    f.add_argument("--account", default="", help="label/IBAN written into the 'account' column")
    f.add_argument("--no-details", action="store_true", help="skip per-transfer detail requests")
    f.add_argument("--raw", action="store_true", help="include raw API data (json only)")
    f.add_argument("--interactive", action="store_true", help="prompt for a login code if needed")
    f.set_defaults(func=cmd_fetch)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
