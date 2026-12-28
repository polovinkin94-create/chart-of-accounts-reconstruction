"""Validation and exact-cent file helpers for a preview-only reconstruction."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import tempfile
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path

ID = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,79}\Z")
AMOUNT = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,2})?\Z")
SIGNED_AMOUNT = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,2})?\Z")


class ReviewError(ValueError):
    """Invalid or unsafe reconstruction input."""


def require_id(value: str, label: str) -> str:
    if not ID.fullmatch(value):
        raise ReviewError(f"{label}: invalid identifier {value!r}")
    return value


def require_text(value: str, label: str) -> str:
    if not value or len(value) > 300 or not value.isprintable():
        raise ReviewError(f"{label}: expected 1–300 printable characters")
    return value


def parse_date(value: str, label: str) -> date:
    try:
        d = date.fromisoformat(value)
        if d.isoformat() != value:
            raise ValueError
        return d
    except ValueError as exc:
        raise ReviewError(f"{label}: use YYYY-MM-DD") from exc


def cents(value: str, signed: bool = False) -> int:
    if not (SIGNED_AMOUNT if signed else AMOUNT).fullmatch(value):
        raise ReviewError(f"invalid monetary field {value!r}; decimal text, at most two places")
    return int(Decimal(value) * 100)


def decimal_text(value: int) -> str:
    return f"{Decimal(value).scaleb(-2):.2f}"


def yes_no(value: str, label: str) -> bool:
    if value not in {"YES", "NO"}:
        raise ReviewError(f"{label}: expected YES or NO")
    return value == "YES"


def read_csv(path: Path, headers: list[str]) -> list[dict[str, str]]:
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            if reader.fieldnames != headers:
                raise ReviewError(f"{path.name}: expected exact headers {','.join(headers)}")
            result = []
            for row in reader:
                if None in row or any(v is None for v in row.values()):
                    raise ReviewError(f"{path.name}:{reader.line_num}: bad field count")
                result.append({k: v.strip() for k, v in row.items()})
            return result
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ReviewError(f"{path.name}: {exc}") from exc


def write_csv(path: Path, headers: list[str], rows: list[dict], numeric: set[str] | None = None) -> None:
    numeric = numeric or set()
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            vals = {}
            for key in headers:
                value = str(row[key])
                if key not in numeric and value[:1] in ("=", "+", "-", "@"):
                    value = "'" + value
                vals[key] = value
            writer.writerow(vals)


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def write_json(path: Path, obj) -> None:
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


@contextmanager
def new_directory(destination: Path):
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ReviewError(f"output directory already exists: {destination}")
    if not destination.parent.is_dir():
        raise ReviewError("output parent directory must exist")
    with tempfile.TemporaryDirectory(prefix=".coa-preview-", dir=destination.parent) as temp:
        stage = Path(temp) / "out"
        stage.mkdir()
        yield stage
        if destination.exists() or destination.is_symlink():
            raise ReviewError(f"output directory already exists: {destination}")
        stage.rename(destination)
