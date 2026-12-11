"""Author-released regional summaries; cp850 source labels retained faithfully."""
import polars as pl
from adapters.common import canonical, metadata, outcomes, participants
CORPUS_META=metadata('Irony Processing')


def source(raw_dir):
    return pl.read_csv((raw_dir/'eye.tsv').read_bytes().decode('cp850').encode(),null_values=['NA']).with_row_index('source_row',offset=1)


def extract_reading_events(raw_dir):
    d=source(raw_dir).with_columns(subj=pl.concat_str(pl.lit('irony_adhd:'),pl.col('ppt_id')),
        doc_id=pl.concat_str(pl.col('item_id'),pl.col('PhraseType'),separator=':'),
        text_id=pl.col('item_id').cast(pl.String),trial_id=pl.col('TRIAL_INDEX').cast(pl.String),
        word_pos=pl.col('IA_ID').replace_strict({'Context Region':1,'Target Phrase Region':2,'Spillover Region':3},return_dtype=pl.Int64),
        word=pl.col('IA_LABEL'),condition=pl.col('PhraseType'),
        ffd_entry=pl.col('Firstfixdur.rt'),gd_entry=pl.col('FirstPassGazeDur.rt'),gpd_entry=pl.col('GoPast.rt'),
        trt=pl.col('Total.rt'),reg_in=pl.col('IA_REGRESSION_IN'),
        source_observation_id=pl.concat_str(pl.lit('eye.tsv:'),pl.col('source_row')))
    return canonical(d,'irony_adhd',text_lang='no',observation_grain='region',coordinate_kind='source_region',
        quality_flags='source_cp850_contains_question_marks',goal='comprehension')


def extract_participants(raw_dir):
    d=source(raw_dir).unique('ppt_id').with_columns(subj=pl.concat_str(pl.lit('irony_adhd:'),pl.col('ppt_id')),
        corpus=pl.lit('irony_adhd'),age=pl.col('AGE').cast(pl.Float64),sex=pl.col('Gender'),
        attrs_json=pl.struct('Group','EDUCATION','list_number').struct.json_encode())
    return d.select('corpus','subj','age','sex','attrs_json')


def extract_outcomes(raw_dir):
    d=source(raw_dir).with_columns(subj=pl.concat_str(pl.lit('irony_adhd:'),pl.col('ppt_id')))
    return outcomes(d,'irony_adhd','subj','TRIAL_INDEX',{'Q1_ACCURACY':'binary','Q2_ACCURACY':'binary','Question2.rt':'ms'})
