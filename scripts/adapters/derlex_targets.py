"""Source target-word observations from the DerLex lexical corpus."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('derlex_targets')
NATIVE_TRIAL_IDS=True
SOURCE='fw9v2_8c1641690d8e.csv'


def extract_reading_events(raw_dir):
    d=read(raw_dir,SOURCE)
    skipped=pl.col('SKP').cast(pl.Float32,strict=False)
    study=pl.col('Study').cast(pl.String)
    sentence=pl.col('SentenceFrameID').cast(pl.String)
    reader=pl.col('SubjectID').cast(pl.String)
    d=d.with_columns(
        subj=pl.concat_str(pl.lit('derlex_targets:'),reader),
        doc_id=pl.concat_str(sentence,study,separator='|'),
        text_id=sentence,trial_id=pl.concat_str(pl.lit('derlex_targets:'),reader,
            pl.lit('|1|'),study,pl.lit('/'),pl.col('List'),pl.lit('/'),
            pl.col('TrialNumber'),pl.lit('/'),sentence),
        word=pl.col('DerivedWord'),word_pos=pl.col('WordPos'),
        skip=skipped, condition=study,
        ffd=pl.when(skipped==0).then(pl.col('FFD').cast(pl.Float32,strict=False)),
        gd=pl.when(skipped==0).then(pl.col('GD').cast(pl.Float32,strict=False)),
        gpd=pl.col('RPD').cast(pl.Float32,strict=False),
        trt=pl.col('TFT').cast(pl.Float32,strict=False),
        nfix=pl.col('FIXC').cast(pl.Float32,strict=False),
        reg_in=pl.col('REGIN').cast(pl.Float32,strict=False),
        reg_out=pl.col('REGOUT').cast(pl.Float32,strict=False),
        source_observation_id=pl.concat_str(pl.lit('fw9v2_8c1641690d8e:'),pl.col('source_row')),
    )
    return canonical(d,'derlex_targets',text_lang='en',
                     observation_grain='target_word',coordinate_kind='source_position')
