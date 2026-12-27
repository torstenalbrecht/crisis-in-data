"""Language: English only, old /en addresses redirect; formats."""
import os
from datetime import date

os.environ.setdefault("DATABASE_URL", "sqlite://")


def test_prefixed_and_formats():
    from app import i18n
    assert i18n.LANGS == ("en",) and i18n.DEFAULT == "en"
    assert i18n.prefixed("/", "en") == "/" and i18n.prefixed("/lage/gaza", "en") == "/lage/gaza"
    assert i18n.fmt_num(1234567, "de") == "1.234.567" and i18n.fmt_num(1234567, "en") == "1,234,567"
    d = date(2026, 3, 5)
    assert i18n.fmt_date_long(d, "de") == "5. März 2026" and i18n.fmt_date_long(d, "en") == "5 March 2026"
    assert i18n.fmt_date_short(d, "de") == "05.03.2026"
    assert str(i18n.text("tile.unbekannt", "en")) == "unbekannt"                  # unknown: raw value
    assert "&lt;b&gt;" in str(i18n.text("brief.week", "de", date="<b>"))          # arguments escaped


def test_english_only_and_redirects(site):
    c, _ = site
    page = c.get("/methodik")
    assert page.status_code == 200 and '<html lang="en">' in page.text
    assert "hreflang" not in page.text and 'class="lang"' not in page.text      # no language switch any more
    assert '<link rel="canonical" href="https://crisisindata.org/methodik">' in page.text
    assert 'href="/#krisen"' in page.text and 'href="/custody"' in page.text
    assert 'href="/lage/gaza"' in c.get("/").text
    for old, new in (("/en", "/"), ("/en/methodik", "/methodik"), ("/en/lage/gaza?x=1", "/lage/gaza?x=1")):
        r = c.get(old, follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == new
    r = c.get("/gibt-es-nicht", headers={"accept": "text/html"})
    assert r.status_code == 404 and "This page does not exist" in r.text
    for old in ("/narrative", "/search", "/lagebilder", "/coordination"):
        assert c.get(old).status_code == 404
