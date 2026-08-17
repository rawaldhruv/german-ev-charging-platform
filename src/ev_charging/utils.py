"""Small parsing and hashing helpers."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any


def clean(value: Any) -> str:
    if value is None:
        return ""
    return unicodedata.normalize("NFC", str(value)).strip()


def parse_decimal(value: Any) -> float | None:
    text = clean(value)
    if not text:
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(Decimal(text))
    except (InvalidOperation, ValueError):
        return None


def parse_power_profile(value: Any) -> list[float]:
    """Parse one or more semicolon-separated published connector powers."""
    values: list[float] = []
    for token in clean(value).split(";"):
        if not token.strip():
            continue
        parsed = parse_decimal(token)
        if parsed is not None:
            values.append(parsed)
    return values


def parse_int(value: Any) -> int | None:
    text = clean(value)
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_german_date(value: Any) -> date | None:
    text = clean(value)
    if not text:
        return None
    try:
        return datetime.strptime(text, "%d.%m.%Y").date()
    except ValueError:
        return None


def natural_key(*parts: Any) -> str:
    payload = "|".join(clean(part).casefold() for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def slug(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", clean(text))
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.casefold()).strip("_")
