"""Potsdam–Allahabad source Hindi word measures and time-stamped fixations."""
import polars as pl
from adapters.common import canonical,canonical_fixations,metadata
from adapters.discovery import read_r
CORPUS_META=metadata('Potsdam-Allahabad Hindi Eyetracking Corpus')
CORPUS_META.update(spdx_license='MIT',redistribution_status='attribution_required',source_repository_url='https://osf.io/dh54b/',
    apa_citation='Husain, S., Vasishth, S., & Srinivasan, N. (2015). Integration and prediction difficulty in Hindi sentence comprehension: Evidence from an eye-tracking corpus. Journal of Eye Movement Research, 8(2), 1–12.',citation_status='verified_author_repository_README')


def extract_reading_events(raw_dir):
    d=pl.read_csv(raw_dir/'hindi_JEMR.csv',null_values=['NA'],infer_schema_length=None).with_row_index('source_row',offset=1)
    d=d.with_columns(subj=pl.concat_str(pl.lit('potsdam_allahabad:'),pl.col('subj')),
        doc_id=pl.concat_str('expt','item',separator=':'),text_id=pl.concat_str('expt','item',separator=':'),
        trial_id=pl.col('trial').cast(pl.String),session_id=pl.col('session').cast(pl.String),
        word_pos=pl.col('roi'),word=pl.col('word_lex'),ffd_entry=pl.col('FFD'),gd_entry=pl.col('FPRT'),
        gpd_entry=pl.col('RPD'),trt=pl.col('TFT'),source_observation_id=pl.concat_str(pl.lit('hindi_JEMR.txt:'),pl.col('source_row')))
    return canonical(d,'potsdam_allahabad',text_lang='hi',observation_grain='word',coordinate_kind='source_word_ROI',
        quality_flags='released_lang_is_Hindi;Urdu_not_present_in_retrieved_source')


def extract_fixation_events(raw_dir):
    d=read_r(raw_dir,'H_allsubjects-fix-charinfo-scdlen.RData')['dout_merged']
    d=d.with_columns(corpus=pl.lit('potsdam_allahabad'),subj=pl.concat_str(pl.lit('potsdam_allahabad:'),pl.col('subj')),
        doc_id=pl.concat_str('expt','item',separator=':'),text_id=pl.concat_str('expt','item',separator=':'),
        trial_id=pl.col('trial').cast(pl.String),word_pos=pl.col('word_id'),start_ms=pl.col('fix_start'),end_ms=pl.col('fix_end'),
        duration_ms=pl.col('dur'),x_px=pl.col('x'),y_px=pl.col('y'),char_index=pl.col('char_pos'),
        source_observation_id=pl.concat_str(pl.lit('H_allsubjects-fix-charinfo-scdlen.RData:'),pl.col('source_row')),
        alignment_status=pl.lit('source_word_id_and_char_pos'),clock_unit=pl.lit('ms'),clock_origin=pl.lit('source_tracker_clock'))
    return canonical_fixations(d)
