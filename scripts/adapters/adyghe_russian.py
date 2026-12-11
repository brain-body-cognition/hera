"""Recover source eye rows before duplicated lexical annotations in two_lang.csv."""
import polars as pl
from adapters.discovery import read,viewer,meta,collapse_eye_join_copies
CORPUS_META=meta('Adyghe–Russian bilingual reading','5ur8d')


def extract_reading_events(raw_dir):
    frames=[]
    for name,language in [('year21 ASC.csv','ady'),('year22 ASC.csv','ady'),('year22 RSC.csv','ru')]:
        d=read(raw_dir,name)
        if name=='year21 ASC.csv':
            d=d.rename({'Trial_Index_':'TRIAL_INDEX','train_status':'practice','task_need':'quest','sent_text.x':'text'})
        d=collapse_eye_join_copies(d,['PARTICIPANT','TRIAL_INDEX','sent_number','text'])
        d=d.with_columns(_doc=pl.concat_str(pl.lit(language+':'),pl.col('sent_number'),pl.col('quest'),separator=':'),
            _position=pl.lit(None,dtype=pl.Int64))
        out=viewer(d,'adyghe_russian',name,'PARTICIPANT','_doc','_doc','_position',language)
        out=out.with_columns(practice=d['practice'].cast(pl.Int8,strict=False),
            quality_flags=pl.concat_str(pl.lit('lexical_join_copies_collapsed;word_positions_withheld;source_rows='),d['_source_rows']),
            phase=pl.Series(['question' if str(x)=='1' else 'reading' for x in d['quest']]))
        frames.append(out)
    return pl.concat(frames,how='diagonal_relaxed')


def extract_participants(raw_dir):
    d=read(raw_dir,'demographics.csv').unique('ID')
    return d.select(pl.lit('adyghe_russian').alias('corpus'),pl.concat_str(pl.lit('adyghe_russian:'),pl.col('ID')).alias('subj'),
        pl.col('AGE').cast(pl.Float64).alias('age'),pl.col('GENDER').alias('sex'),pl.struct(d.columns).struct.json_encode().alias('attrs_json'))
