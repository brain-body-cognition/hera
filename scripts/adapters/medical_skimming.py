"""Passage-level clinical-letter summaries; source trial times remain passage grain."""
import polars as pl
from adapters.common import canonical,outcomes
from adapters.discovery import read,meta
CORPUS_META=meta('Reading and skimming naturalistic clinical letters','64kcb')
SOURCES=['Exp1_font_dataset.txt','Exp2_ContextData.txt','Exp3_VeracityData.txt']


def extract_reading_events(raw_dir):
    frames=[]
    for exp,name in enumerate(SOURCES,1):
        d=read(raw_dir,name,'\t').with_columns(subj=pl.concat_str(pl.lit(f'medical_skimming:E{exp}:'),pl.col('sub')),
            doc_id=pl.concat_str(pl.lit(f'E{exp}:'),pl.col('itm'),pl.col('cond'),separator=':'),text_id=pl.col('itm'),
            gd_entry=pl.col('FPRT'),trt=pl.col('TT'),first_run_nfix=pl.col('FPnofix'),goal=pl.col('task'),condition=pl.col('cond'),
            source_observation_id=pl.concat_str(pl.lit(name+':'),pl.col('source_row')))
        frames.append(canonical(d,'medical_skimming',text_lang='en',observation_grain='passage',coordinate_kind='source_passage',
            phase=f'experiment_{exp}',quality_flags='passage_not_word;FPRT_excludes_blinks_saccades'))
    return pl.concat(frames)


def extract_outcomes(raw_dir):
    d=read(raw_dir,SOURCES[0],'\t').with_columns(subj=pl.concat_str(pl.lit('medical_skimming:E1:'),pl.col('sub')))
    return outcomes(d,'medical_skimming','subj','itm',{'Reading_time':'ms','Read_rate':'words_per_minute','AveFixDur':'ms'})
