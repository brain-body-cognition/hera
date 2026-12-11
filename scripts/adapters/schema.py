"""Versioned storage schemas usable before any HERA data tables exist."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Mapping

import polars as pl

CONTRACT_PATH = Path(__file__).with_name('schema.json')
DTYPES = {name: getattr(pl, name) for name in (
    'String', 'Boolean', 'Int8', 'Int16', 'Int32', 'Int64',
    'UInt8', 'UInt16', 'UInt32', 'UInt64', 'Float32', 'Float64',
)}


def canonical_schema(table: str, path: Path | None = None) -> Mapping[str, pl.DataType]:
    """Load ordered field declarations, rejecting malformed contracts."""
    document = json.loads((path or CONTRACT_PATH).read_text(encoding='utf-8'))
    if document.get('schema_version') != 1 or not isinstance(document.get('tables'), dict):
        raise ValueError('Unsupported HERA schema declaration')
    fields = document['tables'].get(table)
    if not isinstance(fields, list) or not fields:
        raise ValueError(f'No schema declared for {table!r}')
    return field_types(fields)


def field_types(fields):
    result = {}
    for field in fields:
        if not isinstance(field, dict) or set(field) != {'name', 'dtype'}:
            raise ValueError('Each field requires exactly name and dtype')
        name, dtype = field['name'], field['dtype']
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
            raise ValueError(f'Invalid field name: {name!r}')
        if name in result:
            raise ValueError(f'Duplicate schema field: {name}')
        if isinstance(dtype, dict) and set(dtype) == {'struct'} and isinstance(dtype['struct'], list):
            result[name] = pl.Struct(field_types(dtype['struct']))
            continue
        if not isinstance(dtype, str) or dtype not in DTYPES:
            raise ValueError(f'Unsupported storage type: {dtype!r}')
        result[name] = DTYPES[dtype]
    return result
