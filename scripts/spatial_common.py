"""Shared definitions for HERA's token_spatial_pupil event sidecar."""
from pathlib import Path
import hashlib
import numpy as np
import polars as pl

EVENTS = Path('data/parquet/reading_events.parquet')
OUT = Path('data/parquet/token_spatial_pupil.parquet')
CACHE = Path('data/clean/spatial')
KEY = ['corpus', 'subj', 'trial_id', 'text_id', 'word_pos']
FLOATS = ['landing_pos_raw', 'landing_pos_rel', 'saccade_amp_in',
          'saccade_amp_out', 'launch_site', 'ia_left', 'ia_right', 'ia_top',
          'ia_bottom', 'first_fix_x', 'first_fix_y', 'fix_x', 'fix_y',
          'line_id', 'second_pass_dur', 'pupil_mean', 'pupil_min', 'pupil_max',
          'pupil_first_pass', 'pupil_n', 'pupil_n_first_pass', 'pupil_time',
          'pupil_z', 'pupil_xy_resid', 'previous_sac_avg_velocity',
          'comprehension_error', 'canonical_key_multiplicity']
STRINGS = ['spatial_source', 'landing_unit', 'saccade_unit', 'line_method',
           'pupil_method', 'pupil_xy_method']
FLAGS = ['is_line_initial', 'is_line_final', 'landing_out_of_bounds', 'second_pass_ambiguous']


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def n(c):
    # UCL's numeric exports are space-padded; cast only after trimming.
    return pl.col(c).cast(pl.String).str.strip_chars().cast(pl.Float64, strict=False).fill_nan(None)


def csv(path, **kwargs):
    return pl.read_csv(path, infer_schema_length=0, null_values=['.', 'NA', 'NaN', 'nan'], **kwargs)


def align(base, raw, on):
    """Reject ambiguous source keys, assert word agreement, and preserve canonical keys."""
    raw = raw.unique(maintain_order=True)
    assert raw.select(pl.struct(on).n_unique()).item() == raw.height, ('duplicate raw keys', on)
    raw = raw.with_columns(_source_match=pl.lit(True))
    d = base.join(raw, on=on, how='left', validate='m:1')
    if 'source_word' in d.columns:
        # The existing GECO CSV/RDS layer doubles some straight quotes; the
        # canonical word-key builder also removes those quote characters.
        clean = lambda c: pl.col(c).str.strip_chars().str.to_lowercase().str.replace_all('"','',literal=True)
        bad = d.filter(pl.col('source_word').is_not_null() & (clean('word').str.len_chars()>0)
                       & (clean('word') != clean('source_word')))
        assert bad.height == 0, ('source word disagreement', bad.select(on+['word','source_word']).head(5))
    return d


def add_missing(d):
    for cols, dtype in [(FLOATS, pl.Float64), (STRINGS, pl.String), (FLAGS, pl.Boolean)]:
        d = d.with_columns([pl.lit(None, dtype=dtype).alias(c) for c in cols if c not in d.columns])
    return d


def box_geometry(d):
    """First landing relative to the exported IA; physical line edges from all IAs."""
    d = add_missing(d)
    has = pl.col('ia_left').is_not_null() & (pl.col('ia_right') > pl.col('ia_left'))
    rel = (pl.col('first_fix_x')-pl.col('ia_left'))/(pl.col('ia_right')-pl.col('ia_left'))
    d = d.with_columns(landing_pos_rel=pl.when(has).then(rel),
                      landing_unit=pl.when(has).then(pl.lit('pixels_from_ia_left')).otherwise(pl.col('landing_unit')))
    unit = ['subj','trial_id','text_id']
    d = d.sort([*unit, 'word_pos'])
    top, pos = pl.col('ia_top'), pl.col('word_pos')
    for shift, col in [(1,'is_line_initial'), (-1,'is_line_final')]:
        neighbour = top.shift(shift).over(unit)
        adjacent = pos.shift(shift).over(unit)
        edge = adjacent.is_null() | ((top-neighbour).abs() > 1)
        d = d.with_columns(pl.when(top.is_not_null() & (neighbour.is_not_null() | adjacent.is_null()))
                           .then(edge).otherwise(None).alias(col))
    return d.with_columns(line_method=pl.when(top.is_not_null()).then(pl.lit('ia_top_transition'))
                          .otherwise(pl.col('line_method')))


def pupil_transform(d):
    """Trial z scores; within-reader quadratic XY + time adjustment with trial intercepts.

    Adjust z scores so residual units are comparable across tracker scales. The
    fit is a nuisance adjustment, not a calibrated optical correction.
    """
    d = add_missing(d).with_row_index('_row')
    d = d.with_columns(pl.when(pl.col('pupil_mean') > 0).then(pl.col('pupil_mean')).alias('pupil_mean'))
    unit = ['subj','trial_id','text_id']
    d = d.with_columns(pupil_z=(pl.col('pupil_mean')-pl.col('pupil_mean').mean().over(unit)) /
                      pl.col('pupil_mean').std().over(unit))
    d = d.with_columns(pl.when(pl.col('pupil_z').is_finite()).then(pl.col('pupil_z')).alias('pupil_z'))
    # Where only an IA-average pupil is available, first-fixation XY/time are
    # explicitly a proxy; fixation aggregates use means over the same samples.
    d = d.with_columns(_x=pl.coalesce('fix_x','first_fix_x'), _y=pl.coalesce('fix_y','first_fix_y'),
                       _time=pl.coalesce('pupil_time',pl.col('word_pos').cast(pl.Float64)))
    valid = d.filter(pl.all_horizontal([pl.col(c).is_not_null() & pl.col(c).is_finite()
                                        for c in ['pupil_z','_x','_y','_time']]))
    resid = np.full(d.height, np.nan)
    for g in valid.partition_by('subj', maintain_order=True):
        if g.height < 30:
            continue
        coords = g.select('_x','_y','_time').to_numpy()
        sd = coords.std(axis=0)
        coords = (coords-coords.mean(axis=0))/np.where(sd > 0, sd, 1)
        x,y,t = coords.T
        names = ['_nx','_ny','_nxx','_nyy','_nxy','_nt']
        a = np.column_stack([x,y,x*x,y*y,x*y,t])
        q = g.select('trial_id','text_id','pupil_z').hstack(pl.DataFrame(a,schema=names))
        # Absorb trial means on the complete cases, including the outcome.
        q = q.with_columns([(pl.col(c)-pl.col(c).mean().over(['trial_id','text_id'])).alias(c)
                            for c in [*names,'pupil_z']])
        a, z = q.select(names).to_numpy(), q['pupil_z'].to_numpy()
        if len(z)-np.linalg.matrix_rank(a)-q.select(pl.struct('trial_id','text_id').n_unique()).item() < 10:
            continue
        resid[g['_row'].to_numpy()] = z-a@np.linalg.lstsq(a,z,rcond=None)[0]
    return d.with_columns(pl.Series('pupil_xy_resid',resid).fill_nan(None),
        pupil_xy_method=pl.when(pl.Series(resid).is_finite()).then(pl.lit('reader_trial_intercepts_xy_quadratic_time_z_units')))


def finish(d):
    d = add_missing(d)
    # Delayed first entries retain all dwell; never-fixated displayed tokens are zero.
    d = d.with_columns(second_pass_dur=pl.when((pl.col('nfix')==0)|(pl.col('trt')==0)).then(0)
        .when((pl.col('skip')==1)&(pl.col('trt')>0)).then(pl.col('trt'))
        .when((pl.col('skip')==0)&pl.col('gd').is_not_null()&pl.col('trt').is_not_null())
        .then((pl.col('trt')-pl.col('gd')).clip(lower_bound=0)).otherwise(None))
    r = pl.col('landing_pos_rel')
    d = d.with_columns(landing_out_of_bounds=pl.when(r.is_not_null()).then((r<0)|(r>1)))
    d = d.with_columns(pl.when(r.is_between(0,1)).then(r).otherwise(None).alias('landing_pos_rel'))
    return d
