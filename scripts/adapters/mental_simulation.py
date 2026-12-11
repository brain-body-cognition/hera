"""Eyelit/Mental Simulation: complete DANS word IA export and linked assessments."""
import polars as pl
from adapters.common import canonical, metadata, outcomes
CORPUS_META=metadata('Mental Simulation Corpus')
CORPUS_META.update(source_repository_url='https://doi.org/10.17026/dans-zqk-zmqs',sampling_hz='500',tracker_model='EyeLink')
COLS=['RECORDING_SESSION_LABEL','TRIAL_INDEX','IA_ID','IA_LABEL','IA_FIRST_FIX_PROGRESSIVE',
'IA_FIRST_FIXATION_DURATION','IA_FIRST_RUN_DWELL_TIME','IA_REGRESSION_PATH_DURATION','IA_DWELL_TIME',
'IA_FIXATION_COUNT','IA_FIRST_RUN_FIXATION_COUNT','IA_SKIP','IA_REGRESSION_IN','IA_REGRESSION_OUT',
'word_id','textid','textno','itemno']


def extract_reading_events(raw_dir):
    d=pl.read_csv(raw_dir/'IA_report_total.csv',separator='\t',columns=COLS,
        infer_schema_length=None,null_values=['.','NA']).with_row_index('source_row',offset=1)
    d=d.with_columns(subj=pl.concat_str(pl.lit('mental_simulation:'),pl.col('RECORDING_SESSION_LABEL')),
        doc_id=pl.col('textid'),text_id=pl.concat_str(pl.col('textid'),pl.col('itemno'),separator=':'),
        trial_id=pl.col('TRIAL_INDEX').cast(pl.String),word_pos=pl.col('IA_ID'),source_word_pos=pl.col('IA_ID'),
        word=pl.col('IA_LABEL'),source_text_id=pl.col('word_id'),
        skip=pl.col('IA_SKIP'),ffd_entry=pl.col('IA_FIRST_FIXATION_DURATION'),gd_entry=pl.col('IA_FIRST_RUN_DWELL_TIME'),
        gpd_entry=pl.col('IA_REGRESSION_PATH_DURATION'),trt=pl.col('IA_DWELL_TIME'),nfix=pl.col('IA_FIXATION_COUNT'),
        first_run_nfix=pl.col('IA_FIRST_RUN_FIXATION_COUNT'),reg_in=pl.col('IA_REGRESSION_IN'),reg_out=pl.col('IA_REGRESSION_OUT'),
        source_observation_id=pl.concat_str(pl.lit('IA_report_total.csv:'),pl.col('source_row')))
    progressive=(pl.col('IA_FIRST_FIX_PROGRESSIVE')==1)&(pl.col('skip')==0)
    d=d.with_columns(ffd=pl.when(progressive).then(pl.col('ffd_entry')),gd=pl.when(progressive).then(pl.col('gd_entry')),
        gpd=pl.when(progressive).then(pl.col('gpd_entry')))
    return canonical(d,'mental_simulation',text_lang='nl',reader_l1='nl',lang_status='L1',
        observation_grain='word',coordinate_kind='source_position',goal='literary_reading')


def extract_participants(raw_dir):
    d=pl.read_csv((raw_dir/'quest_participantlevel.csv').read_bytes().decode('cp1252').encode(),separator='\t',null_values=['NA'],infer_schema_length=None)
    return d.select(pl.lit('mental_simulation').alias('corpus'),
        pl.concat_str(pl.lit('mental_simulation:'),pl.col('RECORDING_SESSION_LABEL')).alias('subj'),
        pl.col('age').cast(pl.Float64),pl.col('gender').alias('sex'),
        pl.struct(d.columns).struct.json_encode().alias('attrs_json'))


def extract_outcomes(raw_dir):
    d=pl.read_csv(raw_dir/'quest_storylevel.csv',separator='\t',null_values=['NA'],infer_schema_length=None).with_row_index('source_row',offset=1).with_columns(
        subj=pl.concat_str(pl.lit('mental_simulation:'),pl.col('RECORDING_SESSION_LABEL')))
    return outcomes(d,'mental_simulation','subj','textno',{c:'source_scale' for c in d.columns if c not in ['RECORDING_SESSION_LABEL','subj','textno','source_row']})
