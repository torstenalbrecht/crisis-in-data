import pytest

from app import conflicts


@pytest.mark.parametrize("text,expected", [
    ("Luftangriff auf Rafah: mindestens 12 Tote", ["GAZA"]),
    ("UNRWA warnt vor Hunger im Norden des Gazastreifens", ["GAZA"]),
    ("Siedlergewalt im Westjordanland nimmt zu", ["GAZA"]),
    ("RSF erobern El Fasher -- Massaker gemeldet", ["SUDAN"]),
    ("Hungersnot in Darfur bestaetigt (IPC)", ["SUDAN"]),
    ("Kämpfe in Khartum und Omdurman", ["SUDAN"]),
    ("Bundestag debattiert humanitäre Hilfe für Gaza und Sudan", ["GAZA", "SUDAN"]),
])
def test_detect_strong_terms(text, expected):
    assert conflicts.detect(text, conflicts.all_codes()) == expected


@pytest.mark.parametrize("text", [
    "RSF kritisiert Pressefreiheit in Deutschland",          # Reporter ohne Grenzen, nicht Rapid Support Forces
    "Netanjahu trifft Biden in Washington",                  # ein schwacher Begriff reicht nicht
    "Wahl in Südsudan verschoben",                           # Suedsudan ist nicht Sudan
    "South Sudan: floods displace thousands",
    "Gazastreifenförmige Muster",                            # kein Wortanfang/-ende -> kein Treffer
    "",
])
def test_detect_ignores_ambiguous_or_unrelated(text):
    assert conflicts.detect(text, conflicts.all_codes()) == []


def test_two_weak_terms_are_enough():
    assert conflicts.detect("Hamas und IDF vereinbaren Waffenruhe", conflicts.all_codes()) == ["GAZA"]
    assert conflicts.detect("SAF und RSF liefern sich Gefechte", conflicts.all_codes()) == ["SUDAN"]


def test_south_sudan_does_not_hide_real_sudan_mention():
    hits = conflicts.matched_terms("Flüchtlinge aus Sudan erreichen Südsudan", "SUDAN")
    assert hits == ["sudan"]


def test_region_for_is_none_for_multiple_or_none():
    assert conflicts.region_for("Lage in Gaza", conflicts.all_codes()) == "GAZA"
    assert conflicts.region_for("Gaza und Darfur", conflicts.all_codes()) is None
    assert conflicts.region_for("Wetter in Hannover", conflicts.all_codes()) is None


def test_lookups():
    assert conflicts.by_iso3("sdn").code == "SUDAN"
    assert conflicts.by_acled_country("Palestine").code == "GAZA"
    assert conflicts.label(None) == "Uebergreifend"
    assert conflicts.label("gaza") == "Gaza"
    assert conflicts.get(object()) is None


def test_enabled_codes_from_settings(monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "conflicts_enabled", "sudan, XYZ")
    assert conflicts.enabled_codes() == ["SUDAN"]
    monkeypatch.setattr(get_settings(), "conflicts_enabled", "")
    assert conflicts.enabled_codes() == ["GAZA", "SUDAN", "COD", "MMR", "YEM", "UKR"]


def test_filters_use_conflicts_and_explicit_region():
    from app.collectors.base import RawItem
    from app.pipeline.filters import matched_keywords, region_of, is_relevant
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    rw = RawItem("reliefweb", "1", "ReliefWeb: OCHA", None, "Situation report no. 12", None, now, bundesland="SUDAN")
    assert matched_keywords(rw) == ["sudan:quelle"] and region_of(rw) == "SUDAN"
    tg = RawItem("telegram", "2", "kanal", None, "Neue Angriffe in Khan Younis", None, now)
    assert is_relevant(tg) and region_of(tg) == "GAZA"
    assert matched_keywords(tg) == ["gaza:khan younis"]
    other = RawItem("rss", "3", "feed", None, "Bundesliga-Ergebnisse", None, now)
    assert not is_relevant(other) and region_of(other) is None


def test_new_crises_detection_and_pages():
    from app.seo import collect_entries
    codes = conflicts.all_codes()
    assert conflicts.detect("Kämpfe um Goma in Nord-Kivu", codes) == ["COD"]
    assert conflicts.detect("Wahl in der Republik Kongo (Brazzaville)", codes) == []
    assert conflicts.detect("Rede von Karen Müller im Ausschuss", codes) == []        # Vorname, nicht Myanmar
    assert conflicts.detect("Luftangriffe in Sagaing", codes) == ["MMR"]
    assert conflicts.detect("Huthis greifen Hodeidah an", codes) == ["YEM"]
    assert conflicts.detect("Angriff auf Charkiw", codes) == ["UKR"]
    assert len({conflicts.get(c).slug for c in codes}) == len(codes)                 # eindeutige URLs
    assert conflicts.get("kongo").code == "COD" and conflicts.get("ukr").slug == "ukraine" and conflicts.get(None) is None

    class NoDB:
        def scalar(self, *_):
            raise RuntimeError("keine DB")

        def rollback(self):
            pass

    paths = {e.path for e in collect_entries(NoDB())}
    assert {"/lage/kongo", "/lage/ukraine", "/lage/myanmar", "/lage/jemen"} <= paths


def test_order_follows_watchlist():
    codes = conflicts.by_watchlist(conflicts.all_codes())
    ranked = [c for c in codes if conflicts.get(c).watchlist_rank]
    assert codes[:len(ranked)] == ranked
    assert [conflicts.get(c).watchlist_rank for c in ranked] == sorted(conflicts.get(c).watchlist_rank for c in ranked)
    assert codes[0] == "SUDAN" and codes[-1] == "UKR"
