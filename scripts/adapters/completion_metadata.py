"""Verified bibliographic and apparatus metadata for original-source adapters.

Records derive from the HERA source bibliography and document their provenance.
The adapter reads these static public facts independently of installed HERA data.
"""
import json
from pathlib import Path


def metadata(study):
    records=json.loads(Path(__file__).with_name('completion_study_metadata.json').read_text(encoding='utf-8'))
    if study not in records:
        raise KeyError(f'Uncatalogued original-source metadata: {study}')
    return dict(records[study])
