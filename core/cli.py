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


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score transactions and write results.csv")
    parser.add_argument("input", nargs="?", type=Path, default=ORGANIZER_DATASET)
    parser.add_argument("-o", "--output", type=Path, default=RESULTS_PATH)
    options = parser.parse_args(arguments)
    try:
        dataset = ingest(options.input.read_bytes())
        analysis = analyze(dataset.valid)
        count = write_results(analysis.transactions, options.output)
    except (OSError, DataFileError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    suspicious = int((analysis.transactions["risk_score"] >= HIGH_THRESHOLD).sum())
    print(f"{options.output}: {count} transactions, {suspicious} with a score of {HIGH_THRESHOLD} or more, "
          f"{len(dataset.invalid)} rows rejected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
