"""Experiment 1 source regions and experiments 2a/2b critical words; no pooled duplicate."""
import polars as pl
from adapters.common import canonical,outcomes
from adapters.discovery import read,viewer,meta
CORPUS_META=meta('Skim-reading word length and frequency experiments','a79ep')


def extract_reading_events(raw_dir):
    name='Sentence-level measures_IA report.csv';d=read(raw_dir,name,encoding='cp1252')
    d=d.with_columns(_subject=pl.concat_str(pl.lit('E1:'),pl.col('subject')),
        _doc=pl.concat_str('sentence_number','length_condition',separator=':',ignore_nulls=True),condition=pl.col('reading_condition'))
    checks=d.group_by('sentence_number','length_condition').agg(pl.col('IA_ID').unique().sort(),pl.col('sentence').unique())
    for r in checks.to_dicts():
        if len(r['sentence'])!=1 or r['IA_ID']!=list(range(1,len(r['sentence'][0].split())+1)):raise ValueError('Unaligned source sentence IAs')
    anchors=d.filter(pl.col('IA_LABEL')=='N').select('IA_ID','sentence','target_word').unique()
    import re
    for r in anchors.to_dicts():
        if re.sub(r'^\W+|\W+$','',r['sentence'].split()[r['IA_ID']-1]).lower()!=r['target_word'].lower():raise ValueError('Target anchor mismatch')
    d=d.with_columns(IA_LABEL=pl.col('sentence').str.extract_all(r'\S+').list.get(pl.col('IA_ID')-1))
    first=viewer(d,'skim_reading',name,'_subject','_doc','_doc','IA_ID','en','word')
    first=first.with_columns(goal=d['reading_condition'],practice=(d['sentence_type'].str.to_lowercase()=='practice').cast(pl.Int8),quality_flags=pl.lit('source_sentence_IA_count_order_and_target_anchors_verified'))
    frames=[first]
    for exp,name in [('2a','EX2a_IAreport.csv'),('2b','EX2b_IA_report.csv')]:
        frequency='frequency' if exp=='2a' else 'frequency_condition'
        d=read(raw_dir,name,encoding='cp1252').with_columns(subj=pl.concat_str(pl.lit(f'skim_reading:E{exp}:'),pl.col('subject')),
            doc_id=pl.concat_str(pl.lit(f'E{exp}:'),pl.col('sentence_number'),pl.col(frequency),separator=':'),
            text_id=pl.col('sentence_number').cast(pl.String),word=pl.col('target_word'),
            trt=pl.col('IA_DWELL_TIME'),ffd_entry=pl.col('IA_FIRST_FIXATION_DURATION'),gd_entry=pl.col('IA_FIRST_RUN_DWELL_TIME'),
            gpd_entry=pl.col('IA_REGRESSION_PATH_DURATION'),nfix=pl.col('IA_FIXATION_COUNT'),skip=pl.col('IA_SKIP'),
            condition=pl.col('condition'),goal=pl.col('reading_condition'),
            source_observation_id=pl.concat_str(pl.lit(name+':'),pl.col('source_row')))
        frames.append(canonical(d,'skim_reading',text_lang='en',observation_grain='target_word',coordinate_kind='source_target'))
    return pl.concat(frames)
