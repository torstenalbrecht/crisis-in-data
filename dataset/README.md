# Crisis in Data — Humanitarian and Climate Indicators

A versioned snapshot of the key figures shown on [crisisindata.org](https://crisisindata.org):
humanitarian indicators for six crises (Gaza and the West Bank, Sudan, DR Congo, Myanmar, Yemen,
Ukraine) and global climate series. The data is compiled automatically from public primary sources,
normalised into one long-format table and published without any interpretation or AI-generated text.

- **Publisher:** Torsten Albrecht (Crisis in Data)
- **Website:** https://crisisindata.org
- **Code:** https://gitlab.com/privacy-and-activism/crisis-in-data
- **Licence of this compilation:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — the values
  themselves stay subject to the terms of their original sources (see [Sources and licences](#sources-and-licences))

## How to cite

Use the concept DOI to cite the dataset in general, or a version DOI to cite exactly the snapshot you used.
Zenodo shows both on the record page.

> Albrecht, T. (YEAR). *Crisis in Data — Humanitarian and Climate Indicators* (Version X) [Data set].
> Zenodo. https://doi.org/10.5281/zenodo.XXXXXXX

Please also credit the original source of the figures you use (column `source`).

## Files

| File | Content |
|---|---|
| `crisisindata_indicators.csv` | All indicators, one row per value (long format, UTF-8, comma-separated) |
| `sources.csv` | Every source in the snapshot with its URL and number of rows, for attribution |
| `datapackage.json` | Machine-readable description of the tables ([Frictionless Data](https://specs.frictionlessdata.io/data-package/)) |
| `manifest.json` | Snapshot metadata: retrieval time, row counts per crisis, SHA-256 checksums |
| `README.md` | This file |

## Data dictionary — `crisisindata_indicators.csv`

| Column | Type | Description |
|---|---|---|
| `crisis` | string | Crisis code: `GAZA`, `SUDAN`, `COD`, `MMR`, `YEM`, `UKR`; `CLIMATE` for global climate series |
| `dataset` | string | Thematic group, see below |
| `indicator` | string | Name of the indicator as stored by the pipeline (see [Known limitations](#known-limitations)) |
| `area` | string | First-level administrative area (admin1). Empty = nationwide or global |
| `value` | number | The figure. Empty if the source reports no value for the period |
| `unit` | string | Unit of `value` (e.g. people, USD, °C, ppm, million km²) |
| `period_start` | date (ISO 8601) | Start of the reference period, or the reporting day for daily series |
| `period_end` | date (ISO 8601) | End of the reference period. Empty for point-in-time values |
| `source` | string | Original source of the figure |
| `source_url` | URL | Where the figure was retrieved from or where the source documents it |

Rows are unique per `crisis` + `dataset` + `indicator` + `area` + `period_start`.

### Datasets

| `dataset` | Content | Primary source |
|---|---|---|
| `food-security` | Population per IPC phase, current analysis and projections | IPC via HDX HAPI |
| `idps` | Internally displaced people | IOM DTM via HDX HAPI |
| `humanitarian-needs` | People in need, affected, targeted and reached, per sector | OCHA HNO via HDX HAPI |
| `refugees` | Refugees and asylum seekers originating from the country, per host country | UNHCR via HDX HAPI |
| `funding` | Requirements and funding of humanitarian appeals (USD) | OCHA FTS via HDX HAPI |
| `casualties` | Reported killed and injured, daily cumulative (Gaza, West Bank) | Ministry of Health Gaza / UN OCHA via Tech for Palestine |
| `temperature` | Global temperature anomaly per month and year | NASA GISTEMP v4; Copernicus ERA5 (C3S Climate Pulse) |
| `co2` | Atmospheric CO₂ at Mauna Loa, monthly mean | NOAA GML |
| `sea-ice` | Arctic sea ice extent in September | NSIDC Sea Ice Index (G02135) |

## Methodology

1. **Collection.** Collectors fetch each source on a fixed schedule (daily for casualty figures and
   climate series, weekly for HDX HAPI). Every value is stored once per crisis, dataset, indicator, area
   and period. Later corrections by a source overwrite the earlier value (casualty figures are re-fetched
   for the last 45 days).
2. **Normalisation.** Values are converted into the long format above. Units and periods are taken as
   the source reports them. Rows at district level (admin2) are dropped so that nothing is counted twice.
3. **Gaps.** Tech for Palestine fills gaps in the Gaza series with extrapolated values (`ext_` fields).
   These are used only when no reported value exists for that day.
4. **Climate baselines.** NASA GISTEMP anomalies refer to 1951–1980. ERA5 anomalies are published against
   1991–2020 and additionally converted to the pre-industrial period 1850–1900 with the offset used by
   Copernicus (+0.88 °C). The indicator name states the baseline.
5. **No interpretation.** The dataset contains figures only. No AI-generated text, no assessments.
6. **Snapshot.** Each version is a full export of the database state at `manifest.json → retrieved_at`.
   Earlier versions stay available on Zenodo unchanged.

## What is not included

- **ACLED conflict events** (also when aggregated by HDX): ACLED's terms do not allow redistribution.
  Get them directly from [ACLED](https://acleddata.com) or [HDX](https://data.humdata.org).
- **IDMC disaster displacement:** published under a non-commercial licence, which is not compatible
  with CC BY 4.0. Get it directly from [IDMC](https://www.internal-displacement.org).
- **Reports and documents** (ReliefWeb, Bundestag DIP): the site only links to them; the texts belong
  to their publishers.

## Sources and licences

The CC BY 4.0 licence covers the compilation, structure and documentation. Each value keeps the licence
of its source. When you republish figures, credit both Crisis in Data and the original source.

| Source | Terms |
|---|---|
| HDX HAPI (OCHA) and the organisations behind each dataset | Licence per dataset on HDX, mostly CC BY 4.0 or CC BY-IGO; see `source_url` |
| Tech for Palestine (Ministry of Health Gaza, UN OCHA) | See the [Tech for Palestine dataset documentation](https://data.techforpalestine.org/docs/datasets/) <!-- TODO: confirm licence before the first release --> |
| NASA GISTEMP v4 | Free to use; cite "GISTEMP Team, NASA Goddard Institute for Space Studies" |
| Copernicus ERA5 / C3S Climate Pulse | Copernicus licence; credit "Copernicus Climate Change Service / ECMWF" |
| NOAA Global Monitoring Laboratory | Free to use; cite NOAA GML as requested on their site |
| NSIDC Sea Ice Index (G02135) | Free to use; cite the data set as requested by NSIDC |

## Known limitations

- Figures come from parties to a conflict or from organisations with limited access to the affected
  areas. They are the best available reported figures, not verified counts.
- Coverage differs between crises and datasets. A missing row means no data from the source, not zero.
- HDX HAPI datasets are revised by their publishers. Values for past periods can change between versions.

## Corrections and contact

Found an error? Open an issue at https://gitlab.com/privacy-and-activism/crisis-in-data/-/issues
or write via the contact page on [crisisindata.org](https://crisisindata.org). Corrections are listed
in the release notes of the next version.

## Changelog

The changes of each version are in its Zenodo release notes (field "Version notes").
