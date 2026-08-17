"""Extract the Bundesnetzagentur semicolon-delimited publication."""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.request import urlopen

from .utils import clean

HEADER_NAME = "Ladeeinrichtungs-ID"


@dataclass(frozen=True)
class SourceMetadata:
    source_path: str
    sha256: str
    update_date: date | None
    header_line: int
    columns: tuple[str, ...]


def download_source(url: str, destination: Path) -> Path:
    """Download the official source without silently overwriting an existing file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite existing source: {destination}")
    with urlopen(url, timeout=120) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
    return destination


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_source(path: Path) -> SourceMetadata:
    update_date: date | None = None
    header_line = 0
    columns: tuple[str, ...] = ()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for line_number, raw_line in enumerate(stream, start=1):
            row = next(csv.reader([raw_line], delimiter=";"))
            first = clean(row[0] if row else "")
            if first.startswith("Letzte Aktualisierung vom:"):
                value = first.partition(":")[2].strip()
                try:
                    update_date = datetime.strptime(value, "%d.%m.%Y").date()
                except ValueError:
                    update_date = None
            if first == HEADER_NAME:
                header_line = line_number
                columns = tuple(clean(value) for value in row)
                break
    if not header_line:
        raise ValueError(f"Could not find '{HEADER_NAME}' header in {path}")
    return SourceMetadata(
        source_path=str(path),
        sha256=sha256_file(path),
        update_date=update_date,
        header_line=header_line,
        columns=columns,
    )


def iter_source_rows(path: Path, metadata: SourceMetadata | None = None) -> Iterator[dict[str, str]]:
    metadata = metadata or inspect_source(path)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for _ in range(metadata.header_line - 1):
            next(stream)
        reader = csv.DictReader(stream, delimiter=";")
        for row in reader:
            if not row:
                continue
            normalized = {clean(key): clean(value) for key, value in row.items() if key is not None}
            if any(normalized.values()):
                yield normalized
