#!/usr/bin/env python3
"""Build one HERA source bundle from locally authorised original files."""
from __future__ import annotations
import json
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import polars as pl
from hard_data.ingestion import ingest_source, ingest_cli, source_inventory
from hera_add_dataset import stage, load_staged_tables, _append_tables, verify_stage_receipt
from reproducibility.release.hard_pipeline import build_local


def ingest(corpus, raw_dir, output):
    if not re.fullmatch(r"[a-zA-Z0-9_]+", corpus):
        raise ValueError("Expected an adapter namespace")

    def build(source, work, target):
        # The source-specific interpretation remains HERA's responsibility;
        # HaRD owns the fresh staging/output path, validation and atomic install.
        staged = work / "staged"
        stage(corpus, source, staged, lightweight=True)
        tables = load_staged_tables(staged, corpus)
        receipt = verify_stage_receipt(staged, corpus, tables)
        native = work / "data/parquet"
        native.mkdir(parents=True)
        pl.DataFrame(schema={"event_id": pl.Int64}).write_parquet(native / "reading_events.parquet")
        _append_tables(tables, corpus, native)
        receipts = work / "data/derived/native-source-receipts"
        receipts.mkdir(parents=True)
        (receipts / f"{corpus}.json").write_text(json.dumps(receipt, indent=2))
        if source_inventory(source) != receipt["source_sha256"]:
            raise ValueError("Original source files changed during ingestion")
        build_local(work, target, version="v0.4.0-local-source")

    return ingest_source(raw_dir, output, build)


def main(argv=None):
    return ingest_cli(ingest, description=__doc__, argv=argv)


if __name__ == "__main__":
    main()
