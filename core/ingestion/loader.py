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
        raise DataFileError("Похоже, это двоичный файл, а не таблица. Сохраните данные как CSV в кодировке UTF-8 и загрузите снова.")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        notes.append("Файл не в кодировке UTF-8, поэтому прочитан как Windows-1251. Проверьте, что названия городов отображаются верно.")
        return content.decode("cp1251", errors="replace")


def load_csv(content: bytes) -> RawTable:
    """Parse CSV bytes. Rows with the wrong number of fields are kept aside, not dropped."""
    if not content.strip():
        raise DataFileError("Файл пуст. Загрузите CSV со строкой заголовков и хотя бы одной транзакцией.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise DataFileError(f"Файл больше {MAX_UPLOAD_BYTES // 1024 ** 2} МБ. Разделите его на более короткие периоды.")

    notes: list[str] = []
    text = _decode(content, notes)
    first_line = text.lstrip().splitlines()[0]
    delimiter = max(",;\t", key=first_line.count)
    if delimiter != "," and first_line.count(delimiter):
        notes.append("Поля разделены не запятой; разделитель определён автоматически.")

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
        raise DataFileError(f"Структура CSV нарушена около строки {reader.line_num}. Проверьте кавычки и разделители.") from exc

    if not rows and not malformed:
        raise DataFileError("В файле есть заголовок, но нет ни одной транзакции.")

    frame = pd.DataFrame(rows, columns=header, dtype=object)[list(REQUIRED_COLUMNS)].copy()
    frame["source_line"] = pd.Series(lines, dtype="int64")
    return RawTable(frame, malformed, notes)


def _check_header(header: list[str], notes: list[str]) -> None:
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing:
        raise DataFileError(
            f"{'Не хватает обязательных колонок' if len(missing) > 1 else 'Не хватает обязательной колонки'}: "
            f"{', '.join(missing)}. Нужны колонки: {', '.join(REQUIRED_COLUMNS)} (порядок любой)."
        )
    repeated = sorted({column for column in header if column and header.count(column) > 1})
    if repeated:
        raise DataFileError(f"В заголовке повторяются колонки: {', '.join(repeated)}. Оставьте по одной.")
    extra = [column or "(без названия)" for column in header if column not in REQUIRED_COLUMNS]
    if extra:
        notes.append(f"Лишние колонки не учитываются: {', '.join(extra[:10])}.")
