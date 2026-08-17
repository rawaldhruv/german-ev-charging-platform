# Official source, scope and licensing

## Primary sources verified

| Topic | Official Bundesnetzagentur page | Verified detail |
|---|---|---|
| Monthly download | [Downloads und Formulare](https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/DownloadundKontakt.html) | CSV and XLSX dated 28 July 2026 |
| Public interface | [Webserviceschnittstellen](https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/Schnittstellen/artikel.html) | REST; JSON/XML; public dataset updated daily |
| Coverage, grain and license | [FAQ / Begriffe](https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/FAQ/start.html) | Monthly list; one row per Ladeeinrichtung; not exhaustive; CC BY 4.0 |
Verification date: **17 August 2026**.

## Exact publication used

- File: `Ladesaeulenregister_BNetzA_2026-07-28.csv`
- [Official direct download](https://data.bundesnetzagentur.de/Bundesnetzagentur/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/Ladesaeulenregister_BNetzA_2026-07-28.csv)
- Encoding: UTF-8 with BOM
- Delimiter: semicolon
- Decimal convention: German comma
- Metadata/preamble: 10 lines before the field header
- Source grain: one Ladeeinrichtung per CSV record
- Point layout: numbered `SteckertypenN`, `Nennleistung SteckerN`, `EVSE-IDN`, `Public KeyN`, for N = 1…6

## API note

The official page describes a daily public dataset through JSON/XML REST interfaces, but it does not publish a callable OpenAPI contract directly on the page. This repository implements only the documented monthly CSV route; it does not contain a REST adapter.

## Scope caveat

The source covers publicly accessible Ladeeinrichtungen whose notification procedure was fully completed and which are already in operation according to the publication state. Bundesnetzagentur says that the LSV does not enable gapless coverage, so the real number of public Ladeeinrichtungen in Germany is higher. This project must not be used to claim a complete census.

## Attribution

Data source: **bundesnetzagentur.de**, licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Derived exports in this project retain that attribution and license.
