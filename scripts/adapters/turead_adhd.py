"""Original TURead-ADHD eye movements joined to author text and exclusion records."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('turead_adhd')
NATIVE_TRIAL_IDS=True
EYE='d5aj6_36fe79e82b83.csv'
STIMULI='d5aj6_b5ba897654f6.csv'
TRIALS='d5aj6_1c5d7368a93a.csv'


def extract_reading_events(raw_dir):
    eye=read(raw_dir,EYE)
    stimuli=read(raw_dir,STIMULI).drop('source_row')
    trials=read(raw_dir,TRIALS).drop('source_row').rename(
        {'Participant_ID':'RECORDING_SESSION_LABEL'})
    eye=eye.join(stimuli,on=['Stimuli_ID','Stimuli_Page_No','IA_ID'],
                 how='inner',validate='m:1')
    eye=eye.join(trials.select('RECORDING_SESSION_LABEL','Stimuli_ID',
             'Stimuli_Page_No','Trial_Excluded'),
             on=['RECORDING_SESSION_LABEL','Stimuli_ID','Stimuli_Page_No'],
             how='left',validate='m:1')
    # The original study excludes pages marked Yes/NO_RECORDING and AOIs
    # without a unique single-word lexical mapping.
    eye=eye.filter((pl.col('Trial_Excluded')=='No')
                   & ~pl.col('IA_CONTENT').str.contains(r'\s'))
    skipped=pl.col('IA_SKIP').cast(pl.Float32,strict=False)
    progressive=(skipped==0)&(pl.col('IA_FIRST_FIX_PROGRESSIVE').cast(pl.Float32,strict=False)==1)
    person=pl.col('Participant_ID')
    text_id=pl.concat_str(pl.col('Stimuli_ID'),pl.lit('/'),pl.col('Stimuli_Page_No'))
    eye=eye.with_columns(
        subj=person,doc_id=text_id,text_id=text_id,
        trial_id=pl.concat_str(pl.lit('turead_adhd:'),person,
              pl.lit('|1|'),pl.col('RECORDING_SESSION_LABEL'),pl.lit('/'),
              pl.col('Stimuli_Page_No')),
        word_pos=pl.col('IA_ID'),word=pl.col('IA_CONTENT'),
        skip=skipped,
        ffd_entry=pl.col('IA_FIRST_FIXATION_DURATION (TRUE)'),
        gd_entry=pl.col('IA_FIRST_RUN_DWELL_TIME'),
        ffd=pl.when(progressive).then(pl.col('IA_FIRST_FIXATION_DURATION (TRUE)')),
        gd=pl.when(progressive).then(pl.col('IA_FIRST_RUN_DWELL_TIME')),
        gpd=pl.when(progressive).then(pl.col('IA_REGRESSION_PATH_DURATION (TRUE)')),
        trt=pl.col('IA_DWELL_TIME'),first_run_nfix=pl.col('IA_FIRST_RUN_FIXATION_COUNT'),
        nfix=pl.col('IA_FIXATION_COUNT'),reg_in=pl.col('IA_REGRESSION_IN'),
        reg_out=pl.col('IA_REGRESSION_OUT'),
        source_observation_id=pl.concat_str(pl.lit('d5aj6_36fe79e82b83:'),pl.col('source_row')),
    )
    return canonical(eye,'turead_adhd',text_lang='tr',
                     observation_grain='word',coordinate_kind='source_position',
                     goal='comprehension')


def extract_additional_trial_designs(raw_dir, reading_designs):
    """Retain author-recorded trial opportunities without eligible word AOIs.

    The original eye report identifies 725 source trials, including pages
    excluded from word-level analysis. 625 have eligible word observations.
    Preserve the remaining 100 as trial designs with no invented word data.
    """
    raw = read(raw_dir, EYE)
    person = pl.col('Participant_ID')
    trial_label = pl.concat_str(pl.col('RECORDING_SESSION_LABEL'),
                                pl.lit('/'), pl.col('Stimuli_Page_No'))
    trial = raw.select(
        pl.lit('turead_adhd').alias('corpus'),
        person.alias('subj'),
        pl.lit('1').alias('session_id'),
        trial_label.alias('trial_id'),
        pl.concat_str(pl.lit('turead_adhd:'), person, pl.lit('|1|'),
                      trial_label).alias('design_id'),
        pl.lit('turead_adhd').alias('study_id'),
        pl.concat_str(pl.lit('turead_adhd:'), person).alias('participant_id'),
        pl.concat_str(pl.col('Stimuli_ID'),pl.lit('/'),
                      pl.col('Stimuli_Page_No')).alias('text_id'),
        pl.lit('comprehension').alias('goal'),
        pl.lit('observed_source_record').alias('assignment_status'),
        pl.lit('d5aj6_36fe79e82b83').alias('source_id'),
        pl.col('source_row'),
    ).unique(subset=['design_id'], maintain_order=True)
    return trial.join(reading_designs.select('design_id'), on='design_id', how='anti')
