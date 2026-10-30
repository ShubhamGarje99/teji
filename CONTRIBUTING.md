# Contributing

Bug reports, charge-schedule corrections and pull requests are welcome.

## Development setup

```bash
git clone https://github.com/ShubhamGarje99/teji
cd teji
uv sync --group dev
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

## Ground rules

- **Every rate needs a source and an effective date.** Statutory charges change, often mid-year. Add a new `StatutoryRates` entry rather than editing an old one, and cite the circular, notification or Act in the commit.
- **Test money against hand-worked numbers.** A charges test should state the arithmetic in a comment, the way a contract note would. An engine test should check the cash flows by hand, not just that the code runs.
- **No look-ahead.** A strategy only receives the current day's view. Don't add anything that lets it read later data.
- **No NSE data in the repository.** Use `teji.synthetic` for fixtures, or a few hand-written rows that follow NSE's column layout.

## Reporting a charge discrepancy

If teji's charges for a trade don't match your contract note, please open an issue with the trade date, instrument, side, price, quantity and broker, plus each line of the contract note. Leave out your client code and anything else that identifies you.
