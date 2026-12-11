"""Original full CompLex word observations, excluding an identified punctuation artefact."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('complex_full')
NATIVE_TRIAL_IDS=True
SOURCE='82p6x_bdde23d6fd5b.csv'


def extract_reading_events(raw_dir):
    d=read(raw_dir,SOURCE)
    # Two source sentences include 109 standalone punctuation-only AOIs,
    # both with Word='.' and no lexical word opportunity in the reference.
    invalid=((pl.col('SentenceFrameID')=='sentence_675') & (pl.col('WordPosition')==13)
             | (pl.col('SentenceFrameID')=='sentence_577') & (pl.col('WordPosition')==12))
    invalid=invalid & (pl.col('Word')=='.')
    d=d.filter(~invalid)
    skipped=pl.col('SKP').cast(pl.Float32,strict=False)
    reader=pl.col('SubjectID')
    sentence=pl.col('SentenceFrameID')
    d=d.with_columns(
        subj=reader,doc_id=sentence,text_id=sentence,
        trial_id=pl.concat_str(pl.lit('complex_full:'),reader,
            pl.lit('|1|'),pl.col('TrialNumber')),
        word=pl.col('Word'),word_pos=pl.col('WordPosition'),
        skip=skipped,
        ffd=pl.when(skipped==0).then(pl.col('FFD').cast(pl.Float32,strict=False)),
        gd=pl.when(skipped==0).then(pl.col('GD').cast(pl.Float32,strict=False)),
        gpd=pl.col('RPD').cast(pl.Float32,strict=False),
        trt=pl.col('TFT').cast(pl.Float32,strict=False),
        nfix=pl.col('FIXC').cast(pl.Float32,strict=False),
        reg_in=pl.col('REGIN').cast(pl.Float32,strict=False),
        reg_out=pl.col('REGOUT').cast(pl.Float32,strict=False),
        source_observation_id=pl.concat_str(pl.lit('82p6x_bdde23d6fd5b:'),pl.col('source_row')),
    )
    return canonical(d,'complex_full',text_lang='en',
                     observation_grain='word',coordinate_kind='source_position')
