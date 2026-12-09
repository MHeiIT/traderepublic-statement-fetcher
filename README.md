# traderepublic-statement-fetcher

Fetches and downloads account statements and documents from Trade Republic automatically. Unofficial, not affiliated with Trade Republic.

It logs in to Trade Republic, reads the account timeline and exports every booked cash movement (card payments, transfers, direct debits, interest, trades, ...) as CSV or JSON in a bank-independent format. It is used by [homebooks](https://github.com/MHeiIT/homebooks) as a git submodule, but works on its own too.

> Trade Republic has no public API. This tool uses the same private interface as the app, through [pytr](https://github.com/pytr-org/pytr). It can break whenever Trade Republic changes that interface.

## Install

```bash
pip install .            # installs pytr as well
```

## Usage

```bash
export TR_PHONE=+436601234567
export TR_PIN=1234        # or leave unset to be prompted

tr-fetch login                                   # asks for the 4-digit code from the app
tr-fetch fetch --last-month -o november.csv
tr-fetch fetch --since 2026-01-01 --format json --account "Mika privat"
```

The session is saved in `.tr-session/` (change with `--session-dir` or `TR_SESSION_DIR`). As long as it is valid, `fetch` needs no code. When it has expired, `fetch` exits with code 2 and you run `tr-fetch login` again (or pass `--interactive`).

### Output columns

| column | meaning |
| --- | --- |
| `id` | Trade Republic's event id, stable across runs (use it to de-duplicate) |
| `booking_date` | ISO date in Europe/Vienna time |
| `amount` | signed decimal, negative = money out |
| `currency` | usually `EUR` |
| `counterparty` | merchant or sender/recipient name |
| `counterparty_iban` | for transfers and direct debits, if Trade Republic shows it |
| `description` | subtitle and payment reference |
| `kind` | `card_payment`, `card_refund`, `transfer_in`, `transfer_out`, `direct_debit`, `interest`, `dividend`, `tax`, `trade`, `savings_plan`, `fee`, `other` |
| `account` | the value of `--account` |
| `status` | Trade Republic status; cancelled/failed events are left out |

### As a library

```python
from tr_fetcher import TRSession, LoginRequired

s = TRSession(phone, pin, session_dir="/data/tr-session")
if not s.resume():
    seconds = s.start_login()        # Trade Republic sends a code to the phone
    s.complete_login(code_from_user) # e.g. typed into a web form
transactions = s.fetch(since=date(2026, 11, 1), until=date(2026, 11, 30))
```

## Development

```bash
pip install -e '.[dev]'
pytest
```

The tests use a fake API, so they run without a Trade Republic account or network.

## License

MIT
