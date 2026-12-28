"""Read an untrusted CSV into a table of raw strings. No value is interpreted here."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

import pandas as pd

from config.settings import MAX_UPLOAD_BYTES, REQUIRED_COLUMNS


class DataFileError(ValueError):
    """The file cannot be analysed at all. The message is safe to show to a user."""


@dataclass
class RawTable:
    frame: pd.DataFrame  # strings only, plus `source_line`
    malformed: list[tuple[int, str]] = field(default_factory=list)  # (line, raw text)
    notes: list[str] = field(default_factory=list)


def _decode(content: bytes, notes: list[str]) -> str:
    if b"\x00" in content[:4096]:
        raise DataFileError("This looks like a binary file. Export the data as a UTF-8 CSV and upload it again.")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        notes.append("The file is not UTF-8; it was read as Windows-1251. Check that city names look right.")
        return content.decode("cp1251", errors="replace")


def load_csv(content: bytes) -> RawTable:
    """Parse CSV bytes. Rows with the wrong number of fields are kept aside, not dropped."""
    if not content.strip():
        raise DataFileError("The file is empty. Upload a CSV with a header row and at least one transaction.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise DataFileError(f"The file is larger than {MAX_UPLOAD_BYTES // 1024 ** 2} MB. Split it into smaller periods.")

    notes: list[str] = []
    text = _decode(content, notes)
    first_line = text.lstrip().splitlines()[0]
    delimiter = max(",;\t", key=first_line.count)
    if delimiter != "," and first_line.count(delimiter):
        notes.append("The file does not use a comma delimiter; the delimiter was detected automatically.")

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    header: list[str] | None = None
    rows: list[list[str]] = []
    lines: list[int] = []
    malformed: list[tuple[int, str]] = []
    try:
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if header is None:
                header = [cell.strip().lower() for cell in row]
                _check_header(header, notes)
            elif len(row) != len(header):
                malformed.append((reader.line_num, delimiter.join(row)))
            else:
                rows.append(row)
                lines.append(reader.line_num)
    except csv.Error as exc:
        raise DataFileError(f"The CSV structure is broken near line {reader.line_num}: {exc}.") from exc

    if not rows and not malformed:
        raise DataFileError("The file has a header but no transactions.")

    frame = pd.DataFrame(rows, columns=header, dtype=object)[list(REQUIRED_COLUMNS)].copy()
    frame["source_line"] = pd.Series(lines, dtype="int64")
    return RawTable(frame, malformed, notes)


def _check_header(header: list[str], notes: list[str]) -> None:
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        raise DataFileError(
            f"Missing required column{'s' if len(missing) > 1 else ''}: {', '.join(missing)}. "
            f"Expected columns: {', '.join(REQUIRED_COLUMNS)} (any order)."
        )
    repeated = sorted({column for column in header if column and header.count(column) > 1})
    if repeated:
        raise DataFileError(f"The header repeats these columns: {', '.join(repeated)}. Keep one of each.")
    extra = [column or "(unnamed)" for column in header if column not in REQUIRED_COLUMNS]
    if extra:
        notes.append(f"Extra columns were ignored: {', '.join(extra[:10])}.")
