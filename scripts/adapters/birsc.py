"""BiRSC released L2/heritage/child tables; the RSC monolingual baseline is excluded."""
import polars as pl
from adapters.discovery import read,viewer,meta,collapse_eye_join_copies
CORPUS_META=meta('BiRSC bilingual Russian sentence corpus','tcrba')
SOURCES=['L2_27_ALL_DATA.csv','High_proficientHS_21_ALL_DATA.csv','Low_proficientHS_27_ALL_DATA.csv','children_descriptive_stats.csv']


def extract_reading_events(raw_dir):
    frames=[]
    for name in SOURCES:
        d=read(raw_dir,name,'\t').filter(pl.col('DATA_FILE')!='DATA_FILE')
        if 'IA_LABEL' not in d.columns:d=d.with_columns(IA_LABEL=pl.lit(None,dtype=pl.String))
        d=collapse_eye_join_copies(d,['DATA_FILE','item.id','word.serial.no'])
        d=d.with_columns(_position=pl.lit(None,dtype=pl.Int64),_subject=pl.col('DATA_FILE').str.replace(r'\.edf$',''),
            condition=pl.lit(name.split('_ALL')[0].replace('_descriptive_stats.csv','')))
        out=viewer(d,'birsc',name,'_subject','item.id','item.id','_position','ru')
        out=out.with_columns(source_word_pos=d['word.serial.no'].cast(pl.Int64),quality_flags=pl.concat_str(pl.lit('lexical_join_copies_collapsed;source_positions_unverified;source_rows='),d['_source_rows']))
        if 'train_status' in d.columns:
            out=out.with_columns(practice=d['train_status'].cast(pl.Int8,strict=False))
        frames.append(out)
    result=pl.concat(frames,how='diagonal_relaxed')
    # A source reader ID may recur across files; keep that shared identity and
    # retain source/cohort attributes instead of inventing independent people.
    return result
