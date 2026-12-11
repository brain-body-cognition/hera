"""Mechanical helpers for source inventories in the design-map expansion."""
import json
import subprocess
from pathlib import Path
import polars as pl


def file(raw_dir,name):
    found=list(raw_dir.rglob(name))
    if len(found)!=1:raise ValueError(f'Expected one source {name}; found {found}')
    return found[0]


def read(raw_dir,name,separator=',',encoding='utf8'):
    return pl.read_csv(file(raw_dir,name),separator=separator,encoding=encoding,null_values=['NA','.','NaN','nan'],infer_schema_length=None).with_row_index('source_row',offset=1)


def read_r(raw_dir,name):
    source=file(raw_dir,name);out=source.parent/(source.name+'.tables');out.mkdir(exist_ok=True)
    code='a<-commandArgs(TRUE); e<-new.env(); load(a[1],envir=e); for(n in ls(e)){d<-get(n,e);if(is.data.frame(d))write.csv(d,file.path(a[2],paste0(n,".csv")),row.names=FALSE)}'
    if not list(out.glob('*.csv')):subprocess.run(['Rscript','-e',code,str(source),str(out)],check=True)
    return {p.stem:pl.read_csv(p,null_values=['NA'],infer_schema_length=None).with_row_index('source_row',offset=1) for p in out.glob('*.csv')}


def meta(name,node):
    record=json.loads(Path(__file__).with_name('design_sources.json').read_text())[node]
    return dict(full_name=name,apa_citation=record['apa_citation'],
        source_bibtex='@misc{hera_source_'+node+', author={'+ ' and '.join(record['creators'])+'}, title={'+record['title']+'}, url={https://osf.io/'+node+'/}}',
        bibtex_key='hera_source_'+node,doi_or_url=f'https://osf.io/{node}/',source_repository_url=f'https://osf.io/{node}/',
        citation_status=record['citation_status'],spdx_license='LicenseRef-Unverified',
        redistribution_status='source_script_only',tracker_model=None,sampling_hz=None,
        screen_resolution_px=None,viewing_distance_cm=None,license_notes='Source attribution and terms require final publication review.')


def viewer(d,corpus,filename,subject,document,text,position,language,grain='word'):
    from adapters.common import canonical
    d=d.with_columns(subj=pl.concat_str(pl.lit(corpus+':'),pl.col(subject)),
        doc_id=pl.col(document).cast(pl.String),text_id=pl.col(text).cast(pl.String),
        word_pos=pl.col(position).cast(pl.Int64),word=pl.col('IA_LABEL'),
        source_observation_id=pl.concat_str(pl.lit(filename+':'),pl.col('source_row')))
    mapping={'TRIAL_INDEX':'trial_id','IA_SKIP':'skip','IA_FIRST_FIXATION_DURATION':'ffd_entry',
        'IA_FIRST_RUN_DWELL_TIME':'gd_entry','IA_REGRESSION_PATH_DURATION':'gpd_entry',
        'IA_DWELL_TIME':'trt','IA_FIXATION_COUNT':'nfix','IA_FIRST_RUN_FIXATION_COUNT':'first_run_nfix',
        'IA_REGRESSION_IN':'reg_in','IA_REGRESSION_OUT':'reg_out'}
    for source,target in mapping.items():
        if source in d.columns:d=d.with_columns(pl.col(source).alias(target))
    if 'IA_FIRST_FIX_PROGRESSIVE' in d.columns and 'skip' in d.columns:
        good=(pl.col('IA_FIRST_FIX_PROGRESSIVE').cast(pl.Float64)==1.0)&(pl.col('skip')==0)
        d=d.with_columns(*[pl.when(good).then(pl.col(m+'_entry')).alias(m) for m in ['ffd','gd','gpd'] if m+'_entry' in d.columns])
    return canonical(d,corpus,text_lang=language,observation_grain=grain,coordinate_kind='source_position',
        quality_flags='source_entry_semantics_retained;source_specific_design_review_pending')


def collapse_eye_join_copies(d,identity):
    """Collapse source lexical-join copies with identical original eye fields.

    Original source row lists remain explicit in the adapter's quality flags.
    Lexical annotation columns must not participate in source eye identity.
    """
    eye=[c for c in d.columns if c.startswith('IA_')]
    keys=list(dict.fromkeys(identity+eye))
    other=[c for c in d.columns if c not in keys+['source_row']]
    return d.group_by(keys,maintain_order=True).agg(pl.col('source_row').first(),
        pl.col('source_row').cast(pl.String).str.join(',').alias('_source_rows'),
        *[pl.col(c).first() for c in other])
