"""Generate results.csv without the interface: python -m core.cli [input.csv] [-o results.csv]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config.settings import HIGH_THRESHOLD, ORGANIZER_DATASET, RESULTS_PATH
from core.analytics.pipeline import analyze
from core.export.results_exporter import write_results
from core.ingestion.loader import DataFileError
from core.ingestion.validator import ingest
from core.text import number, transactions


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Рассчитать оценки риска и записать results.csv")
    parser.add_argument("input", nargs="?", type=Path, default=ORGANIZER_DATASET,
                        help="файл CSV с транзакциями")
    parser.add_argument("-o", "--output", type=Path, default=RESULTS_PATH,
                        help="куда записать результат")
    options = parser.parse_args(arguments)
    try:
        dataset = ingest(options.input.read_bytes())
        analysis = analyze(dataset.valid)
        count = write_results(analysis.transactions, options.output)
    except DataFileError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        reason = "файл не найден" if isinstance(error, FileNotFoundError) else "нет доступа или файл занят"
        print(f"Ошибка: {reason}: {error.filename}", file=sys.stderr)
        return 1
    suspicious = int((analysis.transactions["risk_score"] >= HIGH_THRESHOLD).sum())
    print(f"{options.output}: {transactions(count)}, с оценкой {HIGH_THRESHOLD} и выше: {number(suspicious)}, "
          f"отклонено строк: {number(len(dataset.invalid))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
