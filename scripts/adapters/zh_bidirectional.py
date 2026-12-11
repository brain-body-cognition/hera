"""Traditional Chinese horizontal/vertical reading; MECO participant overlap unresolved."""
import polars as pl
from adapters.common import canonical,outcomes
from adapters.discovery import read_r,meta
CORPUS_META=meta('Bidirectional Traditional Chinese reading','jyn8s')


def extract_reading_events(raw_dir):
    d=read_r(raw_dir,'eye_data_trimmed_ch_t_bi.rda')['eye_data_ch_t_bi']
    d=d.with_columns(subj=pl.concat_str(pl.lit('zh_bidirectional:'),pl.col('uniform_id')),
        doc_id=pl.concat_str('direction','itemid',separator=':'),
        text_id=pl.concat_str('direction','itemid','screen','sentnum',separator=':'),
        trial_id=pl.col('trialid').cast(pl.String),word_pos=pl.col('wordnum'),source_word_pos=pl.col('wordnum'),
        source_text_id=pl.col('WordID').cast(pl.String),condition=pl.col('direction'),
        skip=pl.col('firstrun.skip'),ffd_entry=pl.col('firstfix.dur'),gd_entry=pl.col('firstrun.dur'),gpd_entry=pl.col('firstrun.gopast'),
        first_run_nfix=pl.col('firstrun.nfix'),trt=pl.col('dur'),reg_in=pl.col('reg.in'),reg_out=pl.col('firstrun.reg.out'),
        source_observation_id=pl.concat_str(pl.lit('eye_data_trimmed_ch_t_bi.rda:'),pl.col('source_row')))
    return canonical(d,'zh_bidirectional',text_lang='zh',observation_grain='word',coordinate_kind='source_sentence_word',
        quality_flags='participant_overlap_with_MECO_HKC_unresolved;H_V_shared_materials;source_geometry_in_pixels')


def extract_outcomes(raw_dir):
    d=read_r(raw_dir,'ch_t_bi_all_acc.rda')['ch_t_bi_all_acc']
    d=d.with_columns(subj=pl.concat_str(pl.lit('zh_bidirectional:hk_bi_'),pl.col('subject').str.extract(r'(\d+)$').str.pad_start(2,'0')),
        _item=pl.concat_str('number','QUESTIONNUM',separator=':'))
    return outcomes(d,'zh_bidirectional','subj','_item',{'ACCURACY':'binary'})
