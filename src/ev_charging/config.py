"""Configuration and official source metadata."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

OFFICIAL_DOWNLOAD_PAGE = "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/DownloadundKontakt.html"
OFFICIAL_API_PAGE = "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/Schnittstellen/artikel.html"
OFFICIAL_FAQ_PAGE = "https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/FAQ/start.html"
DEFAULT_SOURCE_URL = (
    "https://data.bundesnetzagentur.de/Bundesnetzagentur/DE/Fachthemen/"
    "ElektrizitaetundGas/E-Mobilitaet/"
    "Ladesaeulenregister_BNetzA_2026-07-28.csv"
)

VALID_BUNDESLAENDER = {
    "Baden-Württemberg",
    "Bayern",
    "Berlin",
    "Brandenburg",
    "Bremen",
    "Hamburg",
    "Hessen",
    "Mecklenburg-Vorpommern",
    "Niedersachsen",
    "Nordrhein-Westfalen",
    "Rheinland-Pfalz",
    "Saarland",
    "Sachsen",
    "Sachsen-Anhalt",
    "Schleswig-Holstein",
    "Thüringen",
}


@dataclass(frozen=True)
class PipelineConfig:
    """Runtime paths and analytical thresholds."""

    source_path: Path
    output_dir: Path
    source_url: str = DEFAULT_SOURCE_URL
    hpc_threshold_kw: float = 150.0
    germany_lat_min: float = 47.2
    germany_lat_max: float = 55.2
    germany_lon_min: float = 5.8
    germany_lon_max: float = 15.1
