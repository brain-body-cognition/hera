"""Sentence-reading regional summaries plus separately linked picture responses."""
import polars as pl
from adapters.common import canonical,outcomes
from adapters.discovery import read,meta
CORPUS_META=meta('Asymmetry in the Retention of Content and Surface Linguistic Information During Reading in L1 and L2','b6dr4')


def source(raw_dir):
    return read(raw_dir,'data_sentences.txt','\t')


def extract_reading_events(raw_dir):
    d=source(raw_dir).with_columns(subj=pl.concat_str(pl.lit('content_retention:'),pl.col('prtcpt_ID')),
        doc_id=pl.col('text_id').cast(pl.String),text_id=pl.concat_str(pl.col('sentenceid_total'),pl.col('form_sent'),separator=':'),
        trial_id=pl.col('TRIAL_INDEX').cast(pl.String),lang_status=pl.col('Language'),
        source_word_pos=pl.col('REGION_START_IA_ID'),word=pl.col('REGION_LABEL'),condition=pl.col('change'),
        ffd_entry=pl.col('FIRST_FIXATION_DURATION'),gd_entry=pl.col('GAZE_DURATION'),gpd_entry=pl.col('REGRESSION_PATH_DURATION'),
        first_run_nfix=pl.col('FIRST_PASS_FIXATION_COUNT'),trt=pl.col('TOTAL_DURATION'),nfix=pl.col('TOTAL_FIXATION_COUNT'),
        reg_out=pl.col('FIRST_PASS_REGRESSION'),source_observation_id=pl.concat_str(pl.lit('data_sentences.txt:'),pl.col('source_row')))
    # Eight source region measures are negative; retain their source identity,
    # flag them and withhold physically invalid times from canonical durations.
    d=d.with_columns(quality_flags=pl.when((pl.col('gd_entry')<0)|(pl.col('gpd_entry')<0)).then(pl.lit('source_negative_region_duration_withheld')).otherwise(None),
        gd_entry=pl.when(pl.col('gd_entry')>=0).then(pl.col('gd_entry')),gpd_entry=pl.when(pl.col('gpd_entry')>=0).then(pl.col('gpd_entry')))
    return canonical(d,'content_retention',text_lang='de',observation_grain='region',coordinate_kind='source_region',phase='sentence_probe')


def extract_participants(raw_dir):
    d=source(raw_dir).unique('prtcpt_ID')
    return d.select(pl.lit('content_retention').alias('corpus'),pl.concat_str(pl.lit('content_retention:'),pl.col('prtcpt_ID')).alias('subj'),
        pl.col('AGE').cast(pl.Float64).alias('age'),pl.col('Gender').alias('sex'),pl.col('proficiency').cast(pl.String).alias('l2_proficiency'),
        pl.struct('Language','L1','DIALANG').struct.json_encode().alias('attrs_json'))


def extract_outcomes(raw_dir):
    d=source(raw_dir).with_columns(subj=pl.concat_str(pl.lit('content_retention:'),pl.col('prtcpt_ID')))
    result=outcomes(d,'content_retention','subj','TRIAL_INDEX',{'ACCURACY_Pic_Q':'binary','RT_PICT':'ms','RT_SENTENCE':'ms'})
    # Picture fields in the sentence-probe export are entirely filled with -1.
    # Preserve source identities and the raw code while withholding the value.
    missing=pl.col('outcome_name').is_in(['ACCURACY_Pic_Q','RT_PICT'])&(pl.col('value')==-1)
    return result.with_columns(
        pl.when(missing).then(None).otherwise(pl.col('value')).alias('value'),
        pl.when(missing).then(pl.lit('source_value=-1;not_applicable_picture_field_in_sentence_export')).otherwise(pl.lit(None,dtype=pl.String)).alias('response_text'),
        pl.when(missing).then(pl.concat_str('linkage_status',pl.lit(';source_not_applicable_picture_field'))).otherwise(pl.col('linkage_status')).alias('linkage_status'))
