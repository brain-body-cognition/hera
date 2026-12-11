"""Convert staged source identities to the compact canonical event schema."""
from pathlib import Path
import polars as pl

SPATIAL_DUPLICATES=['source_observation_id','observation_grain','coordinate_kind','author_excluded','quality_flags','reconstruction_mapping_status']


def source_first_run_counts(events):
    """Harmonise source-stage first-run counts without an installed archive.

    Call once on a source-stage frame. The original run count is retained as
    the first-entry count; progressive first-pass counts require skip == 0.
    """
    if 'first_run_nfix' not in events.columns:
        return events
    return events.with_columns(
        pl.col('first_run_nfix').alias('first_run_nfix_entry'),
        pl.when(pl.col('skip') == 0).then(pl.col('first_run_nfix')).alias('first_run_nfix'))


def canonicalise_increment(tables,target):
    source=tables.get('reading_events')
    if source is None:return tables
    tables=dict(tables)
    path=Path(target)/'reading_events.parquet'
    # Generic writer fixtures and pre-compaction archives have no event IDs.
    # Only compact archives require the staged-source to canonical-event mapping.
    if 'source_observation_id' not in source.columns or not path.exists() or 'event_id' not in pl.read_parquet_schema(path):
        return tables
    start=(pl.scan_parquet(path).select(pl.col('event_id').max()).collect().item() or 0)+1 if path.exists() else 1
    events=source.with_columns(pl.int_range(start,start+source.height,eager=True,dtype=pl.Int64).alias('event_id'))
    mapping=events.select('corpus','source_observation_id','event_id')
    events=source_first_run_counts(events)
    texts=tables.get('texts')
    if texts is not None and 'passage_content_sha256' in events.columns:
        keys=['corpus','doc_id','text_id']
        hashes=events.group_by(keys).agg(pl.col('passage_content_sha256').drop_nulls().n_unique().alias('_versions'),pl.col('passage_content_sha256').drop_nulls().first())
        assert not hashes.filter(pl.col('_versions')>1).height,'Conflicting source passage hashes'
        if 'passage_content_sha256' not in texts.columns:
            texts=texts.join(hashes.drop('_versions'),on=keys,how='left',validate='1:1',nulls_equal=True)
            tables['texts']=texts
    spatial=tables.get('token_spatial_pupil')
    if spatial is not None:
        # The live sidecar schema includes event_id, but staged rows have only
        # the source identity and therefore carry a null placeholder.
        spatial=spatial.drop('event_id',strict=False).join(mapping,on=['corpus','source_observation_id'],how='left',validate='1:1')
        assert spatial['event_id'].null_count()==0,'Unmapped staged spatial occurrence'
        tables['token_spatial_pupil']=spatial.drop([x for x in SPATIAL_DUPLICATES if x in spatial.columns]).sort('event_id')
    features=tables.get('observation_features')
    if features is not None and {'corpus','observation_id'}<=set(features.columns) and 'observation_id' in events.columns:
        m=events.select('corpus','observation_id','event_id').drop_nulls('observation_id')
        tables['observation_features']=features.join(m,on=['corpus','observation_id'],how='left',validate='m:1')
    tables['reading_events']=events.drop([x for x in ['source_observation_id','observation_id','passage_content_sha256'] if x in events.columns])
    return tables
