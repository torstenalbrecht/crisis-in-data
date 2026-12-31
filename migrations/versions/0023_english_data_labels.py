"""Data labels in English: indicator names, units, the West Bank area and one source name.

The collectors stored German names ("Todesopfer · political_violence", "IPC Phase 5 (aktuell)", unit "Personen").
They now store English ones; this migration renames the rows that are already there, so the API, the CSV
downloads and the number check show English throughout. Values, periods and sources are not touched.

Revision ID: 0023_english_data_labels
Revises: 0022_place_facts
"""
import sqlalchemy as sa
from alembic import op

revision = "0023_english_data_labels"
down_revision = "0022_place_facts"
branch_labels = None
depends_on = None

T = "humanitarian_indicators"
ACLED = ("conflict-events", "conflict-events-adm2")

# (datasets, old start of the indicator name, new start), applied in this order
PREFIXES = [
    (ACLED, "Ereignisse · ", "Events · "),
    (ACLED, "Todesopfer · ", "Fatalities · "),
    (("food-security",), "Bevoelkerung analysiert", "Population analysed"),
    (("idps",), "Binnenvertriebene", "IDPs"),
    (("humanitarian-needs",), "Menschen in Not · ", "In need · "),
    (("humanitarian-needs",), "Betroffene · ", "Affected · "),
    (("humanitarian-needs",), "Zielgruppe · ", "Targeted · "),
    (("humanitarian-needs",), "Erreicht · ", "Reached · "),
    (("humanitarian-needs",), "Gesamt · ", "All · "),
    (("refugees",), "Gefluechtete · ", "Refugees · "),
    (("refugees",), "Asylsuchende · ", "Asylum seekers · "),
    (("refugees",), "Andere Schutzbeduerftige · ", "Others of concern · "),
    (("refugees",), "In fluechtlingsaehnlicher Lage · ", "Refugee-like situation · "),
    (("refugees",), "Binnenvertriebene (UNHCR) · ", "IDPs (UNHCR) · "),
    (("refugees",), "Staatenlose · ", "Stateless · "),
    (("refugees",), "Andere · ", "Others · "),
    (("refugees",), "Personen · ", "People · "),
    (("funding",), "Bedarf · ", "Requirements · "),
    (("funding",), "Finanziert · ", "Funding · "),
]
# (datasets, old part, new part) anywhere in the name
PARTS = [
    (("food-security",), "(aktuell)", "(current)"),
    (("food-security",), "(Projektion 1)", "(first projection)"),
    (("food-security",), "(Projektion 2)", "(second projection)"),
    (("humanitarian-needs",), " · Alle Sektoren", " · All sectors"),
    (("funding",), " · Aufruf", " · Appeal"),
]
# (dataset, old full name, new full name)
NAMES = [
    ("temperature", "Globale Temperaturabweichung (Monat)", "Global temperature anomaly (month)"),
    ("temperature", "Globale Temperaturabweichung (Jahr)", "Global temperature anomaly (year)"),
    ("co2", "CO2 Mauna Loa (Monatsmittel)", "CO2 Mauna Loa (monthly mean)"),
    ("sea-ice", "Arktisches Meereis im September", "Arctic sea ice extent in September"),
    ("disaster-displacement", "Vertreibungen durch Katastrophen", "Disaster displacements"),
] + [("temperature-era5", f"ERA5 Temperaturabweichung gegenueber {base} ({de})",
      f"ERA5 temperature anomaly vs {base} ({en})")
     for base in ("1850-1900", "1991-2020") for de, en in (("Jahr", "year"), ("Monat", "month"), ("Tag", "day"))]
UNITS = [("Personen", "people"), ("Ereignisse", "events"), ("Angriffe", "attacks"),
         ("Mio. km²", "million km²"), ("Vertreibungen", "displacements")]
AREAS = [("casualties", "Westjordanland", "West Bank")]
SOURCES = [("Gesundheitsministerium Gaza via Tech for Palestine", "Ministry of Health Gaza via Tech for Palestine")]


def _in(datasets) -> str:
    return "dataset IN (" + ", ".join(f"'{d}'" for d in datasets) + ")"


def _rename(reverse: bool = False):
    run = op.get_bind().execute
    flip = (lambda a, b: (b, a)) if reverse else (lambda a, b: (a, b))
    for datasets, old, new in PREFIXES:
        old, new = flip(old, new)
        # substr and || work in PostgreSQL and SQLite; LIKE without wildcards in the names themselves
        run(sa.text(f"UPDATE {T} SET indicator = CAST(:new AS VARCHAR) || substr(indicator, CAST(:n AS INTEGER)) "
                    f"WHERE {_in(datasets)} AND indicator LIKE :pat").bindparams(new=new, n=len(old) + 1, pat=old + "%"))
    for datasets, old, new in PARTS:
        old, new = flip(old, new)
        run(sa.text(f"UPDATE {T} SET indicator = replace(indicator, :old, :new) "
                    f"WHERE {_in(datasets)} AND indicator LIKE :pat").bindparams(old=old, new=new, pat="%" + old + "%"))
    for dataset, old, new in NAMES:
        old, new = flip(old, new)
        run(sa.text(f"UPDATE {T} SET indicator = :new WHERE dataset = :ds AND indicator = :old")
            .bindparams(new=new, ds=dataset, old=old))
    for old, new in UNITS:
        old, new = flip(old, new)
        run(sa.text(f"UPDATE {T} SET unit = :new WHERE unit = :old").bindparams(new=new, old=old))
    for dataset, old, new in AREAS:
        old, new = flip(old, new)
        run(sa.text(f"UPDATE {T} SET admin1 = :new WHERE dataset = :ds AND admin1 = :old")
            .bindparams(new=new, ds=dataset, old=old))
    for old, new in SOURCES:
        old, new = flip(old, new)
        run(sa.text(f"UPDATE {T} SET source = :new WHERE source = :old").bindparams(new=new, old=old))


def upgrade():
    _rename()
    with op.batch_alter_table(T) as b:
        b.alter_column("unit", server_default="people", existing_type=sa.String(32), existing_nullable=False)


def downgrade():
    with op.batch_alter_table(T) as b:
        b.alter_column("unit", server_default="Personen", existing_type=sa.String(32), existing_nullable=False)
    _rename(reverse=True)
