"""Source-preserving helpers shared by HERA dataset adapters."""
import hashlib
import json
from pathlib import Path
import polars as pl
from adapters.schema import canonical_schema


def canonical(frame, corpus, **constants):
    """Apply the versioned schema; adapters retain responsibility for semantics."""
    schema = canonical_schema('reading_events')
    frame = frame.with_columns(corpus=pl.lit(corpus), **{k: pl.lit(v) for k, v in constants.items()})
    if 'source_observation_id' not in frame.columns:
        raise ValueError('Adapter must supply a stable source_observation_id')
    if 'source_id' not in frame.columns and 'source_row' in frame.columns:
        suffix=pl.concat_str(pl.lit(':'),pl.col('source_row').cast(pl.String))
        frame=frame.with_columns(pl.when(pl.col('source_observation_id').str.ends_with(suffix))
            .then(pl.col('source_observation_id').str.replace(r':[^:]+$','')).otherwise(pl.lit(None,dtype=pl.String)).alias('source_id'))
    if 'word_key' not in frame.columns and 'word' in frame.columns:
        frame = frame.with_columns(word_key=pl.col('word').str.to_lowercase().str.replace_all(r'^[\p{P}\p{S}\s]+|[\p{P}\p{S}\s]+$', ''))
    columns=[pl.col(k).cast(t, strict=True) if k in frame.columns else pl.lit(None, dtype=t).alias(k)
             for k,t in schema.items()]
    # Staging validates source provenance before publication maps it to event_id.
    if 'source_observation_id' not in schema:
        columns.append(pl.col('source_observation_id').cast(pl.String, strict=True))
    from adapters.duration_contract import withhold_inconsistent_durations
    return withhold_inconsistent_durations(frame.select(columns))


def source_id(filename, row):
    return f'{filename}:{row}'


def metadata(name):
    """Use the captured survey's original bibliography, never invented citations."""
    records=json.loads(Path(__file__).with_name('jakobi_catalogue.json').read_text())
    row=next(r for r in records if r['Name']==name)
    return dict(full_name=row.get('Full name') or name, apa_citation=row['_apa_citation'], source_bibtex=row['_bibtex'],
        citation_status='survey_bibtex_source', bibtex_key=row['_bibtex'].split('{',1)[1].split(',')[0],
        doi_or_url=next((u for k,u in row['_links'] if k=='paper'),None),
        source_repository_url=next((u for k,u in row['_links'] if k=='data'),None),
        spdx_license=row.get('Data license') or 'LicenseRef-Unverified',
        redistribution_status='source_script_only', tracker_model=row.get('Eye-tracker'),
        sampling_hz=row.get('Sampling frequency (Hz)'), screen_resolution_px=row.get('Resolution'),
        viewing_distance_cm=row.get('Eye-to-screen distance (cm)'), font_name=row.get('Font'),
        license_notes='Survey terms retained; redistribution requires source-specific clearance.')


def participants(events):
    return events.filter(pl.col('subj').is_not_null()).group_by('corpus','subj').agg(
        pl.col('reader_l1').drop_nulls().first(),pl.col('site').drop_nulls().first(),
        pl.col('wave').drop_nulls().first(),pl.col('text_lang').drop_nulls().unique().sort().str.join('|').alias('langs_read'),
        pl.len().alias('n_tokens'))


def outcomes(frame, corpus, subj, item, columns, source_id=None):
    """Collapse repeated exports at native participant/item/measure grain.

    Preserve original source-row coordinates before deduplication. Callers may
    supply a registered source_id, or retain a source_id column in the frame.
    Absence of file provenance remains explicit for the release recovery step.
    Conflicting scores for the same native key require an adapter-specific rule.
    """
    result=[]
    source=pl.col('source_id') if 'source_id' in frame.columns else pl.lit(source_id,dtype=pl.String)
    row=pl.col('source_row') if 'source_row' in frame.columns else pl.lit(None,dtype=pl.Int64)
    for name,unit in columns.items():
        d=frame.select(pl.col(subj).cast(pl.String).alias('subj'),pl.col(item).cast(pl.String).alias('item_id'),
            pl.col(name).cast(pl.Float64,strict=False).alias('value'),
            source.cast(pl.String).alias('source_id'),row.cast(pl.Int64).alias('source_row'))
        d=d.filter(pl.col('value').is_not_null()).group_by('subj','item_id','value',maintain_order=True).agg(
            pl.col('source_row').min(),pl.col('source_id').drop_nulls().unique().alias('_source_ids'))
        if d.filter(pl.col('_source_ids').list.len()>1).height:
            raise ValueError(f'{corpus}/{name}: multiple source files for one outcome key')
        d=d.with_columns(pl.col('_source_ids').list.first().alias('source_id')).drop('_source_ids')
        if d.select('subj','item_id').is_duplicated().any():
            raise ValueError(f'{corpus}/{name}: conflicting values for one participant/item outcome')
        d=d.with_columns(corpus=pl.lit(corpus),outcome_name=pl.lit(name),outcome_unit=pl.lit(unit))
        d=d.with_columns(outcome_id=pl.concat_str('corpus','subj','item_id','outcome_name',separator=':'),
            participant_id=pl.col('subj'),study_id=pl.col('corpus'),linkage_status=pl.lit('source_participant_item'))
        result.append(d)
    return pl.concat(result,how='diagonal_relaxed') if result else pl.DataFrame()


def canonical_fixations(frame):
    schema=canonical_schema('fixation_events')
    frame=frame.with_columns(study_id=pl.col('corpus'),participant_id=pl.col('subj'),
        observation_id=pl.concat_str('corpus','source_observation_id',separator=':'),
        observation_type=pl.lit('fixation'),observation_grain=pl.lit('fixation'))
    return frame.select([pl.col(k).cast(t,strict=True) if k in frame.columns else pl.lit(None,dtype=t).alias(k) for k,t in schema.items()])
