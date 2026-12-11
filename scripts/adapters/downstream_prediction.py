"""Full IA histories for all three experiments, avoiding duplicate target summaries."""
import polars as pl
from adapters.discovery import file,viewer,meta
CORPUS_META=meta('Looking for Immediate and Downstream Evidence of Lexical Prediction in Eye Movements during Reading','5rgck')
COLS=['RECORDING_SESSION_LABEL','TRIAL_INDEX','IA_ID','IA_LABEL','IA_SKIP','IA_FIRST_FIX_PROGRESSIVE',
'IA_FIRST_FIXATION_DURATION','IA_FIRST_RUN_DWELL_TIME','IA_REGRESSION_PATH_DURATION','IA_DWELL_TIME',
'IA_FIXATION_COUNT','IA_FIRST_RUN_FIXATION_COUNT','IA_REGRESSION_IN','IA_REGRESSION_OUT','item','constraint','predictability']


def extract_reading_events(raw_dir):
    frames=[]
    for exp in range(1,4):
        name=f'EXP{exp}_Eyetracking_Data.csv'
        d=pl.read_csv(file(raw_dir,name),columns=COLS,infer_schema_length=None,null_values=['.','NA']).with_row_index('source_row',offset=1)
        d=d.with_columns(_subject=pl.concat_str(pl.lit(f'E{exp}:'),pl.col('RECORDING_SESSION_LABEL')),
            _doc=pl.concat_str(pl.lit(f'E{exp}:'),'item','constraint','predictability',separator=':'),
            condition=pl.concat_str('constraint','predictability',separator='|'))
        frames.append(viewer(d,'downstream_prediction',name,'_subject','_doc','_doc','IA_ID','en'))
    return pl.concat(frames)
