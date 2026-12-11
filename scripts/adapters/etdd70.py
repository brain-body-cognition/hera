"""ETDD70 source I2MC metrics; natural, pseudoword and syllable tasks kept apart."""
import polars as pl
from adapters.common import canonical, canonical_fixations, metadata
CORPUS_META=metadata('ETDD70')
CORPUS_META.update(tracker_model='250 Hz binocular tracker (see source README)',sampling_hz='250',spdx_license='CC-BY-4.0',redistribution_status='attribution_required',
    license_notes='Zenodo CC-BY-4.0; authors request contact prior to research use; source oral tasks.')


def extract_reading_events(raw_dir):
    frames=[]
    for path in sorted((raw_dir/'data').glob('*_metrics.csv')):
        d=pl.read_csv(path,infer_schema_length=None).with_row_index('source_row',offset=1).filter(pl.col('aoi_kind')=='subline')
        d=d.sort('aoi').with_row_index('word_pos',offset=1).with_columns(
            subj=pl.concat_str(pl.lit('etdd70:'),pl.col('sid')),
            doc_id=pl.col('stimfile'),text_id=pl.col('stimfile'),trial_id=pl.col('trialid').cast(pl.String),
            word=pl.col('content'),condition=pl.col('task'),
            observation_grain=pl.when(pl.col('task').str.contains('Syllables')).then(pl.lit('syllable')).otherwise(pl.lit('word')),
            skip=pl.col('skipped_aoi'),ffd_entry=pl.col('first_fix_dur_aoi'),
            gd_entry=pl.col('sum_fix_dur_first_visit_aoi'),trt=pl.col('sum_fix_dur_aoi'),
            first_run_nfix=pl.col('n_fix_first_visit_aoi'),nfix=pl.col('n_fix_aoi'),
            source_observation_id=pl.concat_str(pl.lit(path.name+':'),pl.col('source_row')))
        frames.append(canonical(d,'etdd70',text_lang='cs',reader_l1='cs',lang_status='L1',
            coordinate_kind='source_subline',goal='oral_reading',quality_flags='author_I2MC_binocular_metrics;entry_times;source_dwell_and_fixation_sum_differ'))
    return pl.concat(frames,how='diagonal_relaxed')


def extract_participants(raw_dir):
    d=pl.read_csv(raw_dir/'dyslexia_class_label.csv',infer_schema_length=None)
    names=d.columns
    return d.select(pl.lit('etdd70').alias('corpus'),pl.concat_str(pl.lit('etdd70:'),pl.col(names[0])).alias('subj'),
        pl.struct(names).struct.json_encode().alias('attrs_json'),pl.lit('cs').alias('reader_l1'),pl.lit('cs').alias('langs_read'))


def extract_fixation_events(raw_dir):
    frames=[]
    for path in sorted((raw_dir/'data').glob('*_fixations.csv')):
        d=pl.read_csv(path,infer_schema_length=None).with_row_index('source_row',offset=1).with_columns(
            corpus=pl.lit('etdd70'),subj=pl.concat_str(pl.lit('etdd70:'),pl.col('sid')),
            source_observation_id=pl.concat_str(pl.lit(path.name+':'),pl.col('source_row')))
        d=d.with_columns(doc_id=pl.col('stimfile'),text_id=pl.col('stimfile'),trial_id=pl.col('trialid').cast(pl.String),
            start_ms=pl.col('start_ms'),end_ms=pl.col('end_ms'),dur=pl.col('duration_ms'),x_px=pl.col('fix_x'),y_px=pl.col('fix_y'),
            region_label=pl.col('aoi_subline'),clock_unit=pl.lit('ms'),clock_origin=pl.lit('source_EyeLink_clock'),detector=pl.lit('I2MC'),
            alignment_status=pl.lit('source_subline_ROI;canonical_word_position_pending'))
        frames.append(canonical_fixations(d))
    return pl.concat(frames,how='diagonal_relaxed')


def extract_token_spatial_pupil(raw_dir):
    frames=[]
    for path in sorted((raw_dir/'data').glob('*_metrics.csv')):
        d=pl.read_csv(path,infer_schema_length=None).with_row_index('source_row',offset=1)
        frames.append(d.select(pl.concat_str(pl.lit(path.name+':'),pl.col('source_row')).alias('source_observation_id'),
            pl.col('first_fix_land_pos_aoi').cast(pl.Float64,strict=False).alias('landing_pos_rel'),
            pl.lit('source_ROI_relative_fraction').alias('landing_unit')))
    return pl.concat(frames,how='diagonal_relaxed')
