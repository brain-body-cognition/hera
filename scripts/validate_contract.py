#!/usr/bin/env python3
"""Validate a staged increment (--corpus) or audit the full canonical archive (default)."""
import argparse
import json
from pathlib import Path

from hera_add_dataset import ROOT, load_staged_tables, validate


def validate_staged(corpus, stage_dir):
    return validate(load_staged_tables(stage_dir,corpus),corpus)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus')
    parser.add_argument('--database',default='data/hera.duckdb')
    parser.add_argument('--stage-dir',type=Path,default=ROOT/'data/derived/ingestion')
    args=parser.parse_args()
    if args.corpus:
        print(json.dumps(validate_staged(args.corpus,args.stage_dir),indent=2))
    else:
        from hera_qc_audit import audit
        audit(args.database)


if __name__=='__main__':main()
