"""Write corpus increments while retaining archive column metadata."""
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq


def write_increment(path,frame,temporary,corpus):
    if not path.exists():
        frame.write_parquet(temporary,compression='zstd');return
    original=pq.ParquetFile(path)
    old_schema=original.schema_arrow
    old_types=pl.read_parquet_schema(path)
    for name,dtype in old_types.items():
        frame=frame.with_columns(pl.col(name).cast(dtype,strict=True)) if name in frame.columns else frame.with_columns(pl.lit(None,dtype=dtype).alias(name))
    extras=[field for field in frame.to_arrow().schema if field.name not in old_schema.names]
    schema=pa.schema(list(old_schema)+extras,metadata=old_schema.metadata)
    added={field.name:frame.schema[field.name] for field in extras}
    with pq.ParquetWriter(temporary,schema,compression='zstd') as writer:
        for batch in original.iter_batches(batch_size=100000):
            old=pl.from_arrow(batch).filter(pl.col('corpus')!=corpus)
            if not old.height:continue
            old=old.with_columns([pl.lit(None,dtype=dtype).alias(name) for name,dtype in added.items()])
            writer.write_table(old.select(schema.names).to_arrow().cast(schema,safe=True))
        writer.write_table(frame.select(schema.names).to_arrow().cast(schema,safe=True))


def write_key_increment(path,frame,temporary,keys):
    """Append novel global lexical keys without changing existing definitions."""
    if frame.select(keys).is_duplicated().any():
        raise ValueError(f'Duplicate incoming lexical key: {keys}')
    if not path.exists():
        frame.write_parquet(temporary,compression='zstd');return
    original=pq.ParquetFile(path)
    old_schema=original.schema_arrow
    existing=pl.read_parquet(path,columns=keys)
    frame=frame.join(existing,on=keys,how='anti')
    if not frame.height:
        return False
    old_types=pl.read_parquet_schema(path)
    for name,dtype in old_types.items():
        frame=frame.with_columns(pl.col(name).cast(dtype,strict=True)) if name in frame.columns else frame.with_columns(pl.lit(None,dtype=dtype).alias(name))
    extras=[field for field in frame.to_arrow().schema if field.name not in old_schema.names]
    schema=pa.schema(list(old_schema)+extras,metadata=old_schema.metadata)
    added={field.name:frame.schema[field.name] for field in extras}
    with pq.ParquetWriter(temporary,schema,compression='zstd') as writer:
        for batch in original.iter_batches(batch_size=100000):
            old=pl.from_arrow(batch)
            if added:old=old.with_columns([pl.lit(None,dtype=dtype).alias(name) for name,dtype in added.items()])
            writer.write_table(old.select(schema.names).to_arrow().cast(schema,safe=True))
        writer.write_table(frame.select(schema.names).to_arrow().cast(schema,safe=True))
    return True
