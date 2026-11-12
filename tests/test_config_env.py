"""Leere Werte aus .env.example duerfen den Start nicht verhindern (z. B. DIP_API_KEY=)."""
from app.config import Settings


def test_empty_env_values_use_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("CONTACT_EMAIL", "")
    monkeypatch.setenv("DIP_LOOKBACK_DAYS", "")
    s = Settings(_env_file=None)
    assert s.contact_email == "kontakt@crisisindata.org"
    assert s.dip_lookback_days == 3
    monkeypatch.setenv("DIP_LOOKBACK_DAYS", "7")
    assert Settings(_env_file=None).dip_lookback_days == 7
