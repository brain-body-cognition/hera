"""Source R1/R2/R3 region records from function-word error detection."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('function_word_errors')
NATIVE_TRIAL_IDS=True
SOURCE='skw52_740a94315d78.csv'


def extract_reading_events(raw_dir):
    source=read(raw_dir,SOURCE)
    frames=[]
    for region in (1,2,3):
        d=source.with_columns(
            subj=pl.concat_str(pl.lit('function_word_errors:'),pl.col('subj')),
            doc_id=pl.concat_str(pl.col('item'),pl.col('cond'),separator='|'),
            text_id=pl.col('item').cast(pl.String),
            trial_id=pl.concat_str(pl.lit('function_word_errors:'),pl.col('subj'),
                                   pl.lit('|1|'),pl.col('seq')),
            condition=pl.col('cond').cast(pl.String),
            ffd_entry=pl.col(f'ffR{region}').cast(pl.Float32,strict=False),
            gd_entry=pl.col(f'fpR{region}').cast(pl.Float32,strict=False),
            gpd_entry=pl.col(f'gpR{region}').cast(pl.Float32,strict=False),
            trt=pl.col(f'ttR{region}').cast(pl.Float32,strict=False),
            reg_out=pl.col(f'roR{region}').cast(pl.Float32,strict=False),
            source_id=pl.lit('skw52_740a94315d78'),
            source_observation_id=pl.concat_str(pl.lit('skw52_740a94315d78:'),
                                                pl.col('source_row'),pl.lit(f':R{region}')),
        )
        frames.append(canonical(d,'function_word_errors',text_lang='en',
                                observation_grain='region',coordinate_kind='unpositioned',
                                goal='error_detection'))
    return pl.concat(frames,how='vertical')
