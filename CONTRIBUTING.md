# Contributing

Thank you for your interest. Crisis in Data is run by one person on the side. Contributions are welcome, but not every
suggestion can be implemented.

## What helps most

- **Bug reports** with steps to reproduce. Please don't report security issues here, but as described in
  [SECURITY.md](SECURITY.md).
- **New open data sources** on the crises covered (such as further HDX datasets), if possible with a link to the
  documentation of the interface and to the terms of use.
- **Better charts and analyses** with a test that shows what went wrong before.
- **Accessibility** and display on small screens.

## Principles for contributions

- **Open, published data only.** No social media, no scrapers, no leaks, no data about private individuals.
  See the [methodology](https://crisisindata.org/methodik).
- **No secrets.** Run `gitleaks git --staged` or `make secrets` before every commit.
- **Tests:** `pytest -q` must pass. New features bring their own tests.
- Existing code comments are in German, identifiers mostly in English.

## Running locally

```
cp .env.example .env              # enter values
docker compose up -d db
docker compose run --rm app alembic upgrade head
docker compose up app             # http://localhost:3016
docker compose run --rm app python scripts/run_data.py
```

`make test` runs the tests without a database (SQLite in memory).

## Licence

By contributing you agree that your contribution is published under the [GNU AGPL-3.0](LICENSE).
