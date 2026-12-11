"""Source fixation rows from the BSC font-size manipulation."""
import polars as pl
from adapters.common import canonical,canonical_fixations,metadata
CORPUS_META=metadata('BSC Font Size Manipulation')


def source(raw_dir):
    return pl.read_csv(raw_dir/'global.txt',separator='\t',null_values=['NA'],infer_schema_length=None).with_row_index('source_row',offset=1)


def extract_reading_events(raw_dir):
    d=source(raw_dir).with_columns(subj=pl.concat_str(pl.lit('bsc_font:'),pl.col('id')),
        doc_id=pl.concat_str('sn','fs',separator=':'),text_id=pl.col('sn').cast(pl.String),
        source_word_pos=pl.col('wn'),condition=pl.col('fs').cast(pl.String),
        source_observation_id=pl.concat_str(pl.lit('global.txt:'),pl.col('source_row')))
    return canonical(d,'bsc_font',text_lang='zh',observation_grain='fixation',coordinate_kind='source_fixation',
        quality_flags='fixation_rows_not_word_exposure_grid;durations_in_fixation_events;participant_overlap_BSC_unresolved')


def extract_fixation_events(raw_dir):
    d=source(raw_dir).with_columns(corpus=pl.lit('bsc_font'),subj=pl.concat_str(pl.lit('bsc_font:'),pl.col('id')),
        doc_id=pl.concat_str('sn','fs',separator=':'),text_id=pl.col('sn').cast(pl.String),word_pos=pl.col('wn'),
        duration_ms=pl.col('fd'),dur=pl.col('fd'),condition=pl.col('fs').cast(pl.String),
        source_observation_id=pl.concat_str(pl.lit('global.txt:'),pl.col('source_row')),
        alignment_status=pl.lit('source_word_index;word_labels_absent'))
    return canonical_fixations(d)
