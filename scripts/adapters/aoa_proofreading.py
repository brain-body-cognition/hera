"""Author word IA observations in age-of-acquisition and spelling-error detection."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('aoa_proofreading')
NATIVE_TRIAL_IDS=True
SOURCE='8gznv_116e678ae513.csv'


def extract_reading_events(raw_dir):
    d=read(raw_dir,SOURCE)
    skipped=pl.col('IA_SKIP').cast(pl.Float32,strict=False)
    progressive=(skipped==0)&(pl.col('IA_FIRST_FIX_PROGRESSIVE').cast(pl.Float32,strict=False)==1)
    target=pl.col('IA_LABEL').cast(pl.String)
    word_key=target.str.to_lowercase().str.replace_all(
        r'^[\p{P}\p{S}\s]+|[\p{P}\p{S}\s]+$', '')
    condition=pl.concat_str(pl.col('aoa'),pl.col('typo'),separator='/')
    subj=pl.concat_str(pl.lit('aoa_proofreading:'),pl.col('Subject_ID'))
    d=d.with_columns(
        subj=subj,
        doc_id=pl.concat_str(pl.col('item_id'),condition,
                             pl.concat_str(pl.lit('type:'),word_key),separator='|'),
        text_id=pl.col('item_id').cast(pl.String),
        trial_id=pl.concat_str(subj,pl.lit('|1|'),pl.col('TRIAL_INDEX')),
        word=target,word_pos=pl.lit(0,dtype=pl.Int64),
        condition=condition,skip=skipped,
        ffd_entry=pl.col('IA_FIRST_FIXATION_DURATION'),
        gd_entry=pl.col('IA_FIRST_RUN_DWELL_TIME'),
        ffd=pl.when(progressive).then(pl.col('IA_FIRST_FIXATION_DURATION')),
        gd=pl.when(progressive).then(pl.col('IA_FIRST_RUN_DWELL_TIME')),
        trt=pl.col('IA_DWELL_TIME'),first_run_nfix=pl.col('IA_FIRST_RUN_FIXATION_COUNT'),
        source_observation_id=pl.concat_str(pl.lit('8gznv_116e678ae513:'),pl.col('source_row')),
    )
    return canonical(d,'aoa_proofreading',text_lang='en',
                     observation_grain='word',coordinate_kind='lexical_type_only',
                     goal='proofreading')
