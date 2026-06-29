# utils/json_to_csv.py
"""
Fast, automatic JSON -> CSV converter.

Converts every *.json file in a directory to a same-named .csv file,
processing multiple files concurrently ("side by side") for speed.

Performance choices:
  - orjson for parsing (falls back to stdlib json if not installed) —
    significantly faster than stdlib on large/nested payloads.
  - Streaming writes with csv.writer (no pandas, no building giant
    in-memory list-of-dicts first).
  - Nested values (dict/list, e.g. "styles", "reviews") are serialized
    into a single JSON-string cell rather than exploded into many
    columns. This keeps row count == record count, avoids ragged/
    inconsistent columns across records, and avoids expensive
    recursive flattening.
  - ThreadPoolExecutor runs each file's conversion concurrently — these
    are I/O-bound (disk read -> disk write), so threads parallelize
    well even with the GIL.

Usage:
    python utils/json_to_csv.py
    python utils/json_to_csv.py --input-dir data --output-dir data
    python utils/json_to_csv.py --files data/urls.json data/products.json
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

try:
    import orjson

    def _load_json(path: Path) -> Any:
        return orjson.loads(path.read_bytes())

except ImportError:  # pragma: no cover - fallback when orjson isn't installed
    import json

    def _load_json(path: Path) -> Any:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)


def _flatten_value(value: Any) -> Any:
    """Scalars pass through untouched; dict/list become a compact JSON string.

    This is the cheap path: O(1) per field, no recursion into nested
    structures, no schema explosion across records with differing
    nested shapes (e.g. products with 0 vs 5 reviews).
    """
    if isinstance(value, (dict, list)):
        try:
            return orjson.dumps(value).decode("utf-8")
        except NameError:
            import json

            return json.dumps(value, ensure_ascii=False)
    return value


def _collect_fieldnames(records: list[dict]) -> list[str]:
    """Union of keys across all records, preserving first-seen order.

    Single pass, O(n * k). Needed because records may have slightly
    different keys (e.g. a failed scrape missing a field).
    """
    seen: dict[str, None] = {}
    for record in records:
        for key in record.keys():
            seen.setdefault(key, None)
    return list(seen.keys())


def convert_file(json_path: Path, output_dir: Path) -> tuple[Path, int, float]:
    """Convert a single JSON file (list of objects) to CSV.

    Returns (output_path, row_count, seconds_taken) for reporting.
    """
    start = time.perf_counter()

    data = _load_json(json_path)

    # Normalize to a list of dict records.
    if isinstance(data, dict):
        records = [data]
    elif isinstance(data, list):
        records = data
    else:
        raise ValueError(f"{json_path.name}: top-level JSON must be an object or array")

    if not records:
        # Still emit an empty CSV so downstream tooling doesn't break.
        out_path = output_dir / (json_path.stem + ".csv")
        out_path.write_text("", encoding="utf-8")
        return out_path, 0, time.perf_counter() - start

    fieldnames = _collect_fieldnames(records)

    out_path = output_dir / (json_path.stem + ".csv")

    # newline="" required on Windows to avoid blank lines between rows.
    # Large buffering reduces syscall overhead for big files.
    with out_path.open("w", newline="", encoding="utf-8", buffering=1024 * 1024) as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            writer.writerow({k: _flatten_value(v) for k, v in record.items()})

    return out_path, len(records), time.perf_counter() - start


def convert_all(json_paths: list[Path], output_dir: Path, max_workers: int | None = None) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    # I/O-bound work -> thread pool. Cap workers to the number of files;
    # no benefit to more threads than files to process.
    workers = max_workers or min(len(json_paths), 8) or 1

    print(f"Converting {len(json_paths)} file(s) with {workers} worker(s)...")
    overall_start = time.perf_counter()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(convert_file, path, output_dir): path
            for path in json_paths
        }
        for future in as_completed(futures):
            src = futures[future]
            try:
                out_path, row_count, seconds = future.result()
                print(f"  {src.name} -> {out_path.name}  "
                      f"({row_count} rows in {seconds:.3f}s)")
            except Exception as e:
                print(f"  {src.name} FAILED: {e}", file=sys.stderr)

    print(f"Done in {time.perf_counter() - overall_start:.3f}s total.")


def main():
    parser = argparse.ArgumentParser(description="Fast JSON -> CSV converter")
    parser.add_argument("--input-dir", default="data", help="Directory to scan for .json files")
    parser.add_argument("--output-dir", default=None, help="Where to write .csv files (default: same as input-dir)")
    parser.add_argument("--files", nargs="*", default=None, help="Explicit list of JSON files instead of scanning a directory")
    parser.add_argument("--max-workers", type=int, default=None, help="Override concurrent worker count")
    args = parser.parse_args()

    if args.files:
        json_paths = [Path(p) for p in args.files]
    else:
        input_dir = Path(args.input_dir)
        json_paths = sorted(input_dir.glob("*.json"))

    if not json_paths:
        print("No JSON files found.")
        return

    output_dir = Path(args.output_dir) if args.output_dir else json_paths[0].parent
    convert_all(json_paths, output_dir, max_workers=args.max_workers)


if __name__ == "__main__":
    main()