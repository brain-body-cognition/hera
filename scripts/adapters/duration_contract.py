"""Withhold source cells that contradict the duration hierarchy by over 1 ms."""
import polars as pl

RULES=[('gd','gpd'),('ffd_entry','gd_entry'),('gd_entry','trt')]


def withhold_inconsistent_durations(frame):
    """Apply simultaneous original-row masks and retain a flag for every rule."""
    rules=[(a,b) for a,b in RULES if {a,b}<=set(frame.columns)]
    if not rules:return frame
    flags=[pl.col('quality_flags')] if 'quality_flags' in frame.columns else []
    flags += [pl.when(pl.col(a)>pl.col(b)+1).then(pl.lit(f'source_duration_order_{a}_gt_{b}_{b}_withheld')) for a,b in rules]
    return frame.with_columns(
        *[pl.when(pl.col(a)>pl.col(b)+1).then(None).otherwise(pl.col(b)).alias(b) for a,b in rules],
        pl.concat_str(flags,separator=';',ignore_nulls=True).replace('',None).alias('quality_flags'))
