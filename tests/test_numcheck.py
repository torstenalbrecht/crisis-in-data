"""Number check (/check): figures are parsed with their rounding and compared with stored values."""
from datetime import date

import pytest

from app import numcheck
from app.numcheck import parse_figure


@pytest.mark.parametrize("text, value, half", [
    ("12 million", 12e6, 5e5), ("12.4m", 12.4e6, 5e4), ("1,2 Mio.", 1.2e6, 5e4), ("12,000,000", 12e6, 5e5),
    ("640,000", 640e3, 5e3), ("1.5 billion", 1.5e9, 5e7), ("ca. 9,6 Millionen", 9.6e6, 5e4), ("12345", 12345, .5),
    ("70 000", 70e3, 5e3),
])
def test_parse_keeps_the_rounding(text, value, half):
    f = parse_figure(text)
    assert f.value == pytest.approx(value) and f.half == pytest.approx(half)


@pytest.mark.parametrize("text", ["", "38 %", "no figure here", "0"])
def test_parse_rejects(text):
    assert parse_figure(text) is None


def test_labels_are_english():
    assert numcheck.label("food-security", "IPC Phase 5 (first projection)") == "IPC Phase 5 (first projection)"
    assert numcheck.label("food-security", "IPC Phase 3+ (current)") == "IPC Phase 3+ (current analysis)"
    assert numcheck.label("conflict-events", "Fatalities · civilian_targeting") == "Deaths in attacks on civilians"
    assert numcheck.label("refugees", "Refugees · Chad", "Sudan") == "Refugees from Sudan in Chad"
    assert numcheck.label("casualties", "killed_cum") == "Killed"
    assert numcheck.label("humanitarian-needs", "In need · All sectors") == "People in need · all sectors"
    assert numcheck.label("funding", "Funding · HRP") == "Funding received · HRP"
    assert numcheck.label("idps", "IDPs · DTM") == "Internally displaced, DTM"


def test_finds_single_values_region_sums_and_years(site):
    _, factory = site
    db = factory()
    try:
        # seed: IDPs 1,200 (Sept 2026); deaths per month Nord 120 + Sued 40 = 160 national (Oct 2026)
        r = numcheck.check(db, "1,200", "SUDAN")
        top = r["hits"][0]
        assert top.match and top.dataset == "idps" and top.value == 1200 and top.start == date(2026, 9, 1)
        r = numcheck.check(db, "160", "GAZA")
        kinds = {(h.kind, h.what) for h in r["hits"] if h.match}
        assert ("regions", "Deaths in political violence") in kinds
        # yearly total of deaths in 2026: (140+40) + (150+40) + (160+40) ... from the seed months Aug–Oct
        total = sum(100 + 10 * i + 40 for i in range(3))
        r = numcheck.check(db, str(total), "GAZA")
        assert any(h.kind == "year" and h.match and h.start.year == 2026 for h in r["hits"])
        assert numcheck.check(db, "999 billion")["hits"] == []
    finally:
        db.close()


def test_page_and_api(site):
    c, _ = site
    page = c.get("/check?q=1,200&crisis=sudan")
    assert page.status_code == 200 and "Matches" in page.text and "Internally displaced" in page.text
    assert "What these figures count" in page.text and "IOM DTM survey round" in page.text
    assert "No figure found" in c.get("/check?q=abc").text
    assert c.get("/check").status_code == 200
    api = c.get("/api/v1/check?q=1200&crisis=SUDAN").json()
    assert api["results"][0]["match"] is True and api["results"][0]["dataset"] == "idps"
    assert c.get("/api/v1/check?q=abc").status_code == 400
