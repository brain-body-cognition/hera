"""Two author eye-tracking sessions in bimodal novel-vocabulary learning."""
import polars as pl
from adapters.common import canonical
from adapters.discovery import read
from adapters.completion_metadata import metadata

CORPUS_META=metadata('tuzcu')
NATIVE_TRIAL_IDS=True
SOURCES=[('fny7b_e9528eca238f.csv','day1'),('fny7b_7d7d1038b996.csv','immediate')]


def extract_reading_events(raw_dir):
    results=[]
    for filename,session in SOURCES:
        d=read(raw_dir,filename)
        skipped=pl.col('skip').cast(pl.Float32,strict=False)
        label=pl.col('IA_label').cast(pl.String)
        word=label.str.replace(r'^\d+','').str.to_lowercase()
        person=pl.concat_str(pl.lit('tuzcu:'),pl.col('sub'))
        trial=(pl.concat_str(pl.lit('test/'),pl.col('trial_number'))
               if session=='immediate' else pl.col('trial_number'))
        session_label=(pl.col('test_time') if session=='immediate' else pl.col('day'))
        d=d.with_columns(
            subj=person,
            doc_id=pl.concat_str(word,pl.col('group'),
                    pl.concat_str(pl.lit('type:'),word),separator='|'),
            text_id=word,word=word,word_pos=pl.lit(0,dtype=pl.Int64),
            trial_id=pl.concat_str(person,pl.lit('|'),session_label,pl.lit('|'),
                        trial,pl.lit('/'),label),
            phase=pl.col('test_time') if session=='immediate'
                  else pl.lit(None,dtype=pl.String),
            skip=skipped,condition=pl.col('group'),
            trt=pl.col('total_reading_time'),
            gd=pl.when(skipped==0).then(
                pl.col('gaze_duration') if 'gaze_duration' in d.columns else pl.lit(None,dtype=pl.Float32)),
            source_observation_id=pl.concat_str(pl.lit(filename.replace('.csv','')),
                                               pl.lit(':'),pl.col('source_row')),
        )
        results.append(canonical(d,'tuzcu',text_lang='en',
                                 observation_grain='target_word',
                                 coordinate_kind='lexical_type_only',
                                 goal='vocabulary_learning'))
    return pl.concat(results,how='vertical')
