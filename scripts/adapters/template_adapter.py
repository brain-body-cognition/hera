"""Copy to <corpus>.py; supply documented source semantics in fewer than 100 lines."""
import polars as pl
from adapters.common import canonical

CORPUS_META = dict(full_name='Example', apa_citation='Author (year). Title.',
    bibtex_key='author_year', doi_or_url='https://doi.org/...',
    source_repository_url='https://...', spdx_license='LicenseRef-Unverified',
    redistribution_status='source_script_only', tracker_model=None, sampling_hz=None,
    screen_resolution_px=None, viewing_distance_cm=None)

# Cite a page, section or register entry for design decisions. Keep differing
# experiment/site setups as separate records within details.
STUDY_DESIGN = dict(paper_title=None, paper_doi=None, paper_url=None,
    population=None, reading_task=None, text_unit=None, comprehension_check=None,
    event_detection=None, short_fixation=None, details={})


def extract_reading_events(raw_dir):
    d=pl.read_csv(raw_dir/'reading.csv').with_row_index('source_row',offset=1)
    # Document whether source first-pass times require progressive entry. Populate
    # ffd/gd/gpd only with verified progressive measures; use *_entry otherwise.
    d=d.select(pl.col('participant').cast(pl.String).alias('subj'),
        pl.col('sentence').cast(pl.String).alias('text_id'),
        pl.col('sentence').cast(pl.String).alias('doc_id'),
        pl.col('position').alias('word_pos'),pl.col('token').alias('word'),
        pl.col('total_ms').alias('trt'),pl.col('source_row'),
        pl.concat_str(pl.lit('reading.csv:'),pl.col('source_row')).alias('source_observation_id'))
    return canonical(d,'example',observation_grain='word',coordinate_kind='source_position')

# Optional: extract_outcomes, extract_participants, extract_fixation_events.
# Return canonical frames. Missing assessments stay missing; aggregate source
# rows must never be expanded into synthetic individual participants.
# Optional: extract_token_spatial_pupil(raw_dir) returns source_observation_id
# plus source geometry/pupil fields from token_spatial_pupil.parquet. The runner
# joins it to canonical observations and derives common sidecar quantities.
