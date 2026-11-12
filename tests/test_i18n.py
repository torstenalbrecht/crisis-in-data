"""Zweisprachigkeit: /en-Praefix, hreflang, Formate."""
import os
from datetime import date

os.environ.setdefault("DATABASE_URL", "sqlite://")


def test_prefixed_and_formats():
    from app import i18n
    assert i18n.prefixed("/", "de") == "/" and i18n.prefixed("/", "en") == "/en"
    assert i18n.prefixed("/lage/gaza", "en") == "/en/lage/gaza"
    assert i18n.prefixed("/lage/gaza/daten.csv", "en") == "/en/lage/gaza/daten.csv"
    assert i18n.fmt_num(1234567, "de") == "1.234.567" and i18n.fmt_num(1234567, "en") == "1,234,567"
    d = date(2026, 3, 5)
    assert i18n.fmt_date_long(d, "de") == "5. März 2026" and i18n.fmt_date_long(d, "en") == "5 March 2026"
    assert i18n.fmt_date_short(d, "de") == "05.03.2026"
    assert str(i18n.text("tile.unbekannt", "en")) == "unbekannt"                  # unbekannt: Rohwert
    assert "&lt;b&gt;" in str(i18n.text("brief.week", "de", date="<b>"))          # Argumente escaped


def test_language_routing_and_hreflang(site):
    c, _ = site
    de, en = c.get("/methodik"), c.get("/en/methodik")
    assert de.status_code == en.status_code == 200
    assert '<html lang="de">' in de.text and '<html lang="en">' in en.text
    for page in (de.text, en.text):
        assert 'hreflang="de" href="https://crisisindata.org/methodik"' in page
        assert 'hreflang="en" href="https://crisisindata.org/en/methodik"' in page
        assert 'hreflang="x-default"' in page
    assert 'href="/en/lage/gaza"' in en.text and 'href="/methodik" hreflang="de"' in en.text
    assert c.get("/en").status_code == 200
    assert c.get("/en/admin/health").status_code == 404          # Admin nur ohne Praefix
    r = c.get("/gibt-es-nicht", headers={"accept": "text/html"})
    assert r.status_code == 404 and "Diese Seite gibt es nicht" in r.text
    r = c.get("/en/gibt-es-nicht", headers={"accept": "text/html"})
    assert r.status_code == 404 and "This page does not exist" in r.text
    for old in ("/narrative", "/search", "/lagebilder", "/coordination"):
        assert c.get(old).status_code == 404
