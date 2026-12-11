"""Critical-region summaries in number/tense retention; source experiment identity retained."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read,meta
CORPUS_META=meta('Retention of grammatical information by L1 and L2 readers: The role of form and meaning','wuaqc')
CORPUS_META.update(apa_citation='Bordag, D., & Opitz, A. (2025). Retention of grammatical information by L1 and L2 readers: The role of form and meaning. Journal of Memory and Language.')


def extract_reading_events(raw_dir):
    frames=[]
    for name in ['number_data.txt','tense_data.txt']:
        d=read(raw_dir,name,'\t')
        d=d.with_columns(subj=pl.concat_str(pl.lit('grammatical_retention:'),pl.col('participantID')),
            doc_id=pl.concat_str(pl.lit(name+':'),pl.col('itemID')),
            text_id=pl.concat_str(pl.col('itemID'),pl.col('sequpart'),pl.col('change'),pl.col('form'),separator=':'),
            trial_id=pl.col('TRIAL_INDEX').cast(pl.String),lang_status=pl.col('Language'),
            condition=pl.concat_str('change','sequpart','alternation','form',separator='|'),
            ffd_entry=pl.col('FIRST_FIXATION_DURATION'),gd_entry=pl.col('GAZE_DURATION'),
            gpd_entry=pl.col('REGRESSION_PATH_DURATION'),trt=pl.col('TOTAL_DURATION'),reg_out=pl.col('FIRST_PASS_REGRESSION'),
            source_observation_id=pl.concat_str(pl.lit(name+':'),pl.col('source_row')))
        frames.append(canonical(d,'grammatical_retention',text_lang='de',observation_grain='region',coordinate_kind='source_critical_region',
            phase=name.split('_')[0],quality_flags='region_labels_absent;shared_source_reader_IDs_across_experiments'))
    return pl.concat(frames)


def extract_participants(raw_dir):
    frames=[]
    for name in ['number_data.txt','tense_data.txt']:
        d=read(raw_dir,name,'\t').select('participantID','AGE','Gender','Language','proficiency').unique('participantID')
        frames.append(d)
    d=pl.concat(frames,how='diagonal_relaxed').unique('participantID')
    return d.select(pl.lit('grammatical_retention').alias('corpus'),pl.concat_str(pl.lit('grammatical_retention:'),pl.col('participantID')).alias('subj'),
        pl.col('AGE').cast(pl.Float64).alias('age'),pl.col('Gender').alias('sex'),pl.col('proficiency').cast(pl.String).alias('l2_proficiency'),
        pl.struct('Language').struct.json_encode().alias('attrs_json'))
