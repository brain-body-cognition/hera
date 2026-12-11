"""Corpus-local enrichments; preserve unavailable measures as missing."""
import hashlib
import polars as pl
from adapters.common import participants
from spatial_common import FLOATS, STRINGS, FLAGS, add_missing, finish, pupil_transform
KEY=['corpus','doc_id','text_id','word_pos']
SPATIAL_SCHEMA = {
    'event_id': pl.Int64, 'corpus': pl.String, 'subj': pl.String,
    'trial_id': pl.String, 'text_id': pl.String, 'word_pos': pl.Int64,
    **{name: pl.Float32 for name in FLOATS},
    **{name: pl.String for name in STRINGS},
    **{name: pl.Boolean for name in FLAGS},
}


def enrich(events):
    positioned=events.filter(pl.all_horizontal(pl.col(k).is_not_null() for k in KEY) & pl.col('word').is_not_null())
    tokens=positioned.group_by(KEY).agg(pl.col('word').first(),pl.col('word_key').first(),pl.col('text_lang').first(),
        pl.col('word').n_unique().alias('n_word_variants'),pl.col('coordinate_kind').first()).sort(KEY)
    tokens=tokens.with_columns(syntax_model=pl.lit('pending_corpus_scoped_syntax'),surprisal_status=pl.lit('pending_corpus_scoped_language_model'))
    grains={tuple(r[k] for k in KEY[:3]):r['_grains'] for r in events.group_by(KEY[:3]).agg(pl.col('observation_grain').unique().alias('_grains')).to_dicts()}
    texts=[]
    for unit in tokens.partition_by(KEY[:3],maintain_order=True):
        row=unit.row(0,named=True);lang=row['text_lang']
        valid=unit['n_word_variants'].max()==1 and unit['word_pos'].max()-unit['word_pos'].min()+1==unit.height
        # A regional IA label is not a word token and must not enter word NLP.
        grain=grains[tuple(row[k] for k in KEY[:3])]
        valid=valid and grain==['word']
        text=('' if lang in ['zh','ja'] else ' ').join(unit['word'].to_list()) if valid else None
        texts.append({**{k:row[k] for k in KEY[:3]},'text_lang':lang,'n_ias':unit.height,
            'reconstructed_text':text,'n_words_display':unit.height if valid else None,
            'text_hash':hashlib.sha256(text.encode()).hexdigest() if text else None,
            'reconstruction_source':'reading_events:source_position' if valid else 'unavailable_or_ambiguous'})
    profiles=events.filter(pl.col('subj').is_not_null()).group_by('corpus','subj','text_lang','lang_status').agg(pl.len().alias('n_tokens'),
        *[expr for m in ['ffd','gd','trt','skip','ffd_entry','gd_entry'] for expr in
          [pl.col(m).mean().alias(m+'_mean'),pl.col(m).std().alias(m+'_sd'),pl.col(m).count().alias('n_'+m)]])
    result={'participants':participants(events),'reader_profiles':profiles}
    if texts:result['texts']=pl.DataFrame(texts)
    if tokens.height:result['text_tokens']=tokens
    return result


def spatial(events, source=None):
    """Build the source-observation sidecar, retaining unavailable fields as null."""
    schema=SPATIAL_SCHEMA
    if source is not None and source.height:
        if 'source_observation_id' not in source.columns:
            raise ValueError('Spatial adapter output requires source_observation_id')
        if source['source_observation_id'].n_unique()!=source.height:
            raise ValueError('Duplicate spatial source_observation_id')
        allowed=(set(schema)-{'corpus','subj','trial_id','text_id','word_pos'})|{'source_observation_id'}
        unknown=set(source.columns)-allowed-{'corpus'}
        if unknown:raise ValueError(f'Unknown spatial columns: {sorted(unknown)}')
        if 'corpus' in source.columns and source.filter(pl.col('corpus')!=events['corpus'][0]).height:
            raise ValueError('Wrong spatial corpus namespace')
        values=[c for c in source.columns if c in allowed and c!='source_observation_id']
        source=source.select('source_observation_id',*values)
        d=events.join(source,on='source_observation_id',how='left',validate='m:1')
    else:
        d=events
    d=add_missing(d)
    d=d.with_columns(
        spatial_source=pl.col('spatial_source').fill_null(pl.concat_str(pl.lit('adapter:'),pl.col('corpus'))),
        saccade_unit=pl.col('saccade_unit').fill_null('source_units_unavailable'),
        pupil_method=pl.when(pl.col('pupil_mean').is_not_null()).then(pl.lit('adapter_source_value')).otherwise(pl.col('pupil_method')),
    )
    d=pupil_transform(d)
    d=finish(d).with_columns(
        landing_out_of_bounds=pl.when(pl.col('landing_pos_rel').is_not_null()).then(~pl.col('landing_pos_rel').is_between(0,1)),
        landing_pos_rel=pl.when(pl.col('landing_pos_rel').is_between(0,1)).then(pl.col('landing_pos_rel')),
    )
    columns=[pl.col(name).cast(dtype,strict=False) if name in d.columns else pl.lit(None,dtype=dtype).alias(name)
             for name,dtype in schema.items()]
    # This is a staged join key; canonical publication replaces it with event_id.
    if 'source_observation_id' not in schema:
        columns.append(pl.col('source_observation_id').cast(pl.String,strict=True))
    return d.select(columns)
