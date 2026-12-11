"""Original word-level exposure reports for spacing in orthographic learning."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('spacing')
NATIVE_TRIAL_IDS=True
SOURCE='3be4w_cfc10848481a.csv'
POSTTEST='3be4w_06b5efb5c75c.csv'
AGGREGATE_TRT='3be4w_33fb99bfab2b.csv'


def extract_reading_events(raw_dir):
    d=read(raw_dir,SOURCE)
    skip=pl.col('IA_SKIP').cast(pl.Float32,strict=False)
    target=pl.col('target').cast(pl.String)
    exposure=pl.col('exposure').cast(pl.String)
    d=d.with_columns(
        quality_flags=pl.when(pl.struct('sid','target','exposure').is_duplicated()).then(pl.lit('duplicate_source_occurrence')).otherwise(pl.lit(None,dtype=pl.String)),
        subj=pl.concat_str(pl.lit('spacing:'),pl.col('sid')),
        doc_id=pl.concat_str(target,pl.col('condition'),pl.concat_str(pl.lit('type:'),target),separator='|'),
        text_id=target, word=target, word_pos=pl.lit(0,dtype=pl.Int64),
        trial_id=pl.concat_str(pl.lit('spacing:'),pl.col('sid'),pl.lit('|1|'),target,pl.lit('/'),exposure),
        skip=skip, trt=pl.col('IA_DWELL_TIME'),
        ffd=pl.when(skip==0).then(pl.col('IA_FIRST_FIXATION_DURATION')),
        gd=pl.when(skip==0).then(pl.col('IA_FIRST_RUN_DWELL_TIME')),
        reg_in=pl.col('IA_REGRESSION_IN'),
        condition=pl.col('condition'),
        source_observation_id=pl.concat_str(pl.lit('3be4w_cfc10848481a:'),pl.col('source_row')),
    )
    return canonical(d,'spacing',text_lang='en',observation_grain='target_word',
                     coordinate_kind='lexical_type_only',goal='orthographic_learning')


def extract_outcomes(raw_dir):
    """Unique post-test and author aggregate records on the original outcome units.

    The post-test phase is explicit; a delay interval is not inferred from the
    export filename. Aggregate dwell is an author-derived outcome, not a new
    observation. Available sources are independently retained.
    """
    result=[]
    for filename,subject,measure,value_field,unit in (
        (POSTTEST,'sid','orthographic_accuracy','Correct','binary'),
        (AGGREGATE_TRT,'Participant.Public.ID','author_aggregate_learning_dwell','TRT','ms')):
        paths=list(raw_dir.rglob(filename))
        if not paths:continue
        d=read(raw_dir,filename)
        source_id=filename.removesuffix('.csv')
        phase=pl.col('Task.Name') if filename==POSTTEST else pl.lit('derived_exposure_total')
        value=pl.col(value_field).cast(pl.Float64,strict=True)
        if unit=='binary' and d.filter(value.is_not_null() & ~value.is_in([0.,1.])).height:
            raise ValueError('Unknown spelling-test accuracy code')
        x=d.select(
            pl.concat_str(pl.lit('spacing:'),pl.col(subject)).alias('subj'),
            pl.col('Task.Name').cast(pl.String).alias('session_id'),
            pl.col('ANSWER').cast(pl.String).alias('item_id'),
            pl.col('condition').cast(pl.String),phase.cast(pl.String).alias('phase'),
            pl.col('source_row').cast(pl.Int64),value.alias('value'),
            (pl.col('Response').cast(pl.String) if 'Response' in d.columns else pl.lit(None,dtype=pl.String)).alias('response_text'))
        x=x.with_columns(corpus=pl.lit('spacing'),study_id=pl.lit('spacing'),
            participant_id=pl.col('subj'),source_id=pl.lit(source_id),outcome_name=pl.lit(measure),
            outcome_unit=pl.lit(unit),delay_days=pl.lit(None,dtype=pl.Float64),
            linkage_status=pl.lit('participant_item_only'),
            outcome_id=pl.concat_str(pl.lit('spacing:'+source_id+':'+measure+':'),pl.col('source_row')))
        result.append(x)
    return pl.concat(result,how='diagonal_relaxed') if result else pl.DataFrame()
