#!/usr/bin/env python3
"""Stage or promote one HERA source corpus and rebuild the canonical HaRD archive."""
import argparse
import fcntl
import importlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import polars as pl

from adapters.enrichment import enrich, spatial

ROOT=Path(__file__).resolve().parents[1]
LEXICAL_KEYS={'word_norms_multilingual':['text_lang','word_key'],'word_lexicon_en':['word_key']}


from hard_data import file_sha256 as digest
from hard_data.ingestion import source_inventory


def validate(tables, corpus):
    e=tables['reading_events'];errors=[]
    for name in ['corpus','source_observation_id','observation_grain']:
        if e[name].null_count():errors.append(f'null {name}')
    if e['source_observation_id'].n_unique()!=e.height:errors.append('duplicate source_observation_id')
    if e.filter(pl.col('corpus')!=corpus).height:errors.append('wrong corpus namespace')
    for name in ['ffd','gd','gpd','ffd_entry','gd_entry','gpd_entry','trt','nfix']:
        if e.filter(pl.col(name).is_not_null() & (~pl.col(name).is_finite() | (pl.col(name)<0))).height:errors.append(f'invalid {name}')
    for name in ['skip','reg_in','reg_out']:
        if e.filter(pl.col(name).is_not_null() & ~pl.col(name).is_in([0.0,1.0])).height:errors.append(f'invalid binary {name}')
    bad=e.filter((pl.col('skip')==1)&pl.any_horizontal(pl.col(name)>0 for name in ['ffd','gd','gpd']))
    if bad.height:errors.append(f'{bad.height} skipped rows with progressive duration')
    participants=tables.get('participants')
    participant_keys=participants.select('corpus','subj') if participants is not None and participants.height else e.select('corpus','subj').drop_nulls()
    if participants is not None and participants.height and participants.select('corpus','subj').is_duplicated().any():errors.append('duplicate participant key')
    for name in ['reading_events','fixation_events','outcomes','reader_profiles']:
        frame=tables.get(name)
        if frame is not None and frame.height and {'corpus','subj'}<=set(frame.columns):
            linked=frame.drop_nulls(['corpus','subj']).select('corpus','subj').unique()
            if linked.join(participant_keys,on=['corpus','subj'],how='anti').height:errors.append(f'orphan {name} participant')
    f=tables.get('fixation_events')
    if f is not None and f.height:
        if f['source_observation_id'].n_unique()!=f.height:errors.append('duplicate fixation source identity')
        duration=pl.coalesce(pl.col('duration_ms'),pl.col('dur'))
        if f.filter(duration.is_not_null() & ((duration<0)|~duration.is_finite())).height:errors.append('invalid fixation duration')
    outcomes=tables.get('outcomes')
    if outcomes is not None and outcomes.height:
        if outcomes['outcome_id'].n_unique()!=outcomes.height:errors.append('duplicate outcome_id')
        if outcomes.filter(pl.col('value').is_not_null() & ~pl.col('value').is_finite()).height:errors.append('nonfinite outcome')
    texts=tables.get('texts')
    if texts is not None:
        positioned=e.filter(pl.col('word_pos').is_not_null() & pl.col('word').is_not_null())
        if positioned.join(texts.select('corpus','doc_id','text_id'),on=['corpus','doc_id','text_id'],how='anti').height:errors.append('orphan texts')
    tokens=tables.get('text_tokens')
    if tokens is not None and tokens.height:
        keys=['corpus','doc_id','text_id','word_pos']
        if tokens.select(keys).is_duplicated().any():errors.append('duplicate text token key')
        if texts is None or tokens.join(texts.select(keys[:-1]),on=keys[:-1],how='anti').height:errors.append('orphan text tokens')
    sidecar=tables.get('token_spatial_pupil')
    if sidecar is not None and sidecar.height:
        key=['corpus','source_observation_id']
        if sidecar.select(key).is_duplicated().any():errors.append('duplicate spatial source identity')
        if sidecar.join(e.select(key),on=key,how='anti').height or e.select(key).join(sidecar.select(key),on=key,how='anti').height:errors.append('spatial sidecar does not match reading events')
    result=dict(corpus=corpus,rows=e.height,participants=e['subj'].drop_nulls().n_unique(),
        errors=errors,valid=not errors,progressive_skip_violations=bad.height)
    if errors:raise ValueError(json.dumps(result))
    return result


def load_staged_tables(stage_dir, corpus):
    out=stage_dir/corpus
    tables={path.stem:pl.read_parquet(path) for path in out.glob('*.parquet')}
    if 'reading_events' not in tables:raise ValueError(f'No staged increment for {corpus}: {out}')
    return tables


def prepare_stage_directory(out):
    """Remove previous table outputs so restaging cannot republish stale optionals."""
    out.mkdir(parents=True,exist_ok=True)
    for path in [*out.glob('*.parquet'),out/'manifest.json',out/'citation.bib']:
        if path.exists():path.unlink()


@contextmanager
def publication_lock(target):
    lock=target/'.ingestion.lock'
    with lock.open('w') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        yield


def _overlay_participants(base, source):
    overlap=[name for name in source.columns if name in base.columns and name not in ['corpus','subj']]
    result=base.join(source,on=['corpus','subj'],how='full',coalesce=True,suffix='_source',validate='1:1')
    for name in overlap:result=result.with_columns(pl.coalesce(pl.col(name+'_source'),pl.col(name)).alias(name)).drop(name+'_source')
    return result


def source_enrichment(adapter, raw, events):
    """Import author measures and derive local structure without model caches."""
    from adapters.design_links import designs, link_outcomes
    events, design = designs(events, native_trial_ids=bool(getattr(adapter, 'NATIVE_TRIAL_IDS', False)))
    tables = {'reading_events': events, 'trial_designs': design, **enrich(events)}
    # Original trial streams can contain valid source trials without any
    # eligible word observation. Preserve those study-design denominators.
    additional = getattr(adapter, 'extract_additional_trial_designs', None)
    if additional is not None:
        source_only = additional(raw, design)
        if source_only.height:
            if source_only['design_id'].n_unique() != source_only.height:
                raise ValueError('Source-only trial identities must be unique')
            if source_only.join(design.select('design_id'), on='design_id', how='semi').height:
                raise ValueError('Source-only trials overlap reading-linked trials')
            tables['trial_designs'] = pl.concat([design, source_only], how='diagonal_relaxed')
    for name in ['outcomes', 'participants', 'fixation_events']:
        method = getattr(adapter, 'extract_' + name, None)
        if method:
            frame = method(raw)
            if frame.height:
                tables[name] = (_overlay_participants(tables[name], frame)
                                if name == 'participants' else frame)
    if 'outcomes' in tables:
        linked, links = link_outcomes(tables['outcomes'], design,
                                      source_dirs={events['corpus'][0]: raw})
        tables['outcomes'] = linked
        if links.height:
            tables['outcome_links'] = links
    native_spatial = getattr(adapter, 'extract_token_spatial_pupil', lambda _: None)(raw)
    tables['token_spatial_pupil'] = spatial(events, native_spatial)
    return tables


def full_enrichment(adapter, raw, events, out):
    # Both source-only and enriched paths share native trial/outcome identity.
    # Optional features may not change the underlying experimental contexts.
    tables=source_enrichment(adapter,raw,events)
    events=tables['reading_events']
    from adapters.incremental_norms import build
    extra,english,norms=build(events)
    tables['word_norms_multilingual']=extra;tables['word_lexicon_en']=english
    tokens=tables.get('text_tokens')
    if tokens is not None and tokens.height:
        from adapters.language_model import score
        from adapters.nlp import annotate
        tokens=score(annotate(tokens,events,norms=norms),events,out/'lm_cache')
        tables['text_tokens']=tokens
    if events['subj'].drop_nulls().len():
        from sl1068_enrich_profiles_spatial import PK, profile
        from sl1068_profile_contract import add_static_metadata
        profile_events=events
        if tokens is not None and tokens.height:
            profile_events=events.drop('surprisal',strict=False).join(tokens.select('corpus','doc_id','text_id','word_pos','surprisal_doc'),
                on=['corpus','doc_id','text_id','word_pos'],how='left',validate='m:1').rename({'surprisal_doc':'surprisal'})
        profiles=profile(events['corpus'][0],profile_events,norms.select('text_lang','word_key',pl.col('zipf_wordfreq').alias('zipf')),
            token_frame=tokens,sample_by_design=True)
        tables['reader_profiles']=add_static_metadata(profiles,tables['participants'],PK)
    return tables


def stage(corpus, raw, stage_dir, lightweight=False):
    original_source_sha256=source_inventory(raw)
    adapter=importlib.import_module('adapters.'+corpus)
    events=adapter.extract_reading_events(raw)
    out=stage_dir/corpus;prepare_stage_directory(out)
    tables=(source_enrichment(adapter, raw, events) if lightweight
            else full_enrichment(adapter,raw,events,out))
    meta={**adapter.CORPUS_META,'corpus':corpus,'n_observations':events.height,
        'n_participants':events['subj'].drop_nulls().n_unique(),'primary_table':'reading_events'}
    tables['corpora']=pl.DataFrame([meta])
    from hera_study_designs import COLUMNS, adapter_record
    design = adapter_record(corpus, meta, getattr(adapter, 'STUDY_DESIGN', {}))
    tables['study_designs'] = pl.DataFrame([design], schema={k: pl.String for k in COLUMNS})
    validation=validate(tables,corpus)
    for name,frame in tables.items():frame.write_parquet(out/f'{name}.parquet',compression='zstd')
    subprocess.run([sys.executable, str(ROOT/'scripts/validate_contract.py'),
        '--corpus',corpus,'--stage-dir',str(stage_dir)],check=True,cwd=ROOT)
    manifest=dict(validation=validation,metadata=meta,tables={name:frame.height for name,frame in tables.items()},
        staged_table_sha256={name:digest(out/f"{name}.parquet") for name in tables},
        adapter_code_sha256=digest(Path(adapter.__file__)),
        source_sha256=original_source_sha256,
        enrichment_status=dict(structural='complete',syntax='annotated_or_withheld_per_token_status',
            lexical_norms='new_keys_staged',language_model_surprisal='scored_or_withheld_per_token_status',
            spatial_pupil_aggregation='source_adapter_or_explicitly_unavailable',reader_profiles='complete_with_identification_status'))
    if lightweight:
        manifest['enrichment_status'] = dict(structural='complete',
            syntax='available_after_optional_enrichment', lexical_norms='available_after_optional_enrichment',
            language_model_surprisal='available_after_optional_enrichment',
            spatial_pupil_aggregation='source_values_and_documented_local_transforms',
            reader_profiles='source_measure_summaries')
        manifest['completion_scope'] = 'source_measurements_and_local_structure'
    if meta.get('source_bibtex'):(out/'citation.bib').write_text(meta['source_bibtex']+'\n')
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))
    return manifest


def _append_tables(tables, corpus, target, replace=False):
    """Publish a staged increment, deleting every old corpus row on replacement."""
    from adapters.store import write_increment, write_key_increment
    from hera_event_schema import canonicalise_increment
    tables=canonicalise_increment(tables,target)
    corpus_tables=[]
    for path in target.glob('*.parquet'):
        if 'corpus' in pl.read_parquet_schema(path):
            corpus_tables.append(path.stem)
            exists=pl.scan_parquet(path).filter(pl.col('corpus')==corpus).select(pl.len()).collect().item()
            if exists and not replace:raise ValueError(f'{corpus} already in {path.stem}; use --replace explicitly')
    for name,frame in tables.items():
        path=target/f'{name}.parquet'
        if path.exists() or 'corpus' in frame.schema:continue
        if name not in LEXICAL_KEYS:raise ValueError(f'{name} is not a corpus or supported lexical table')
    names={name for name,frame in tables.items() if 'corpus' in frame.schema}
    if replace:names.update(corpus_tables)
    pending=[]
    for name in sorted(names):
        path=target/f'{name}.parquet';frame=tables.get(name)
        if frame is None:
            if not path.exists():continue
            frame=pl.DataFrame(schema=pl.read_parquet_schema(path))
        temporary=path.with_suffix('.ingest.tmp')
        write_increment(path,frame,temporary,corpus);pending.append((temporary,path))
    for name,keys in LEXICAL_KEYS.items():
        frame=tables.get(name)
        if frame is None or not frame.height:continue
        path=target/f'{name}.parquet';temporary=path.with_suffix('.ingest.tmp')
        if write_key_increment(path,frame,temporary,keys):pending.append((temporary,path))
    for temporary,path in pending:os.replace(temporary,path)


def append_tables(tables, corpus, replace=False):
    target=ROOT/'data/parquet'
    with publication_lock(target):_append_tables(tables,corpus,target,replace)


def verify_stage_receipt(stage_dir,corpus,tables):
    stage=stage_dir/corpus
    receipt=json.loads((stage/'manifest.json').read_text())
    expected=receipt.get('staged_table_sha256')
    if not expected or set(expected)!=set(tables):
        raise ValueError('Restage source tables to create an exact promotion receipt')
    if receipt.get('tables')!={name:frame.height for name,frame in tables.items()}:
        raise ValueError('Staged table counts differ from source receipt')
    for name,sha in expected.items():
        if digest(stage/f'{name}.parquet')!=sha:raise ValueError(f'Staged source table changed: {name}')
    return receipt


def publish_tables(tables, corpus, replace=False, *, source_receipt):
    target=ROOT/'data/parquet'
    with publication_lock(target):
        _append_tables(tables,corpus,target,replace)
        # Only a successfully promoted source receipt belongs to the current
        # native archive; an unpromoted, newly staged corpus is not provenance.
        receipts=ROOT/'data/derived/native-source-receipts'
        receipts.mkdir(parents=True,exist_ok=True)
        tmp=receipts/f'.{corpus}.json.tmp'
        tmp.write_text(json.dumps(source_receipt,indent=2)+'\n')
        os.replace(tmp,receipts/f'{corpus}.json')
        # Native files are source staging only. The normal append path
        # installs one fresh canonical HaRD bundle, never a second legacy DB.
        sys.path.insert(0,str(ROOT))
        from reproducibility.release.hard_pipeline import build_current
        return build_current(ROOT)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus',required=True);parser.add_argument('--raw-dir',type=Path)
    parser.add_argument('--stage-dir',type=Path,default=ROOT/'data/derived/ingestion')
    parser.add_argument('--append',action='store_true');parser.add_argument('--replace',action='store_true')
    parser.add_argument('--validate-only',action='store_true')
    parser.add_argument('--lightweight',action='store_true',
        help='Import author measures and local structure without optional model/lexicon enrichment')
    args=parser.parse_args();os.chdir(ROOT)
    if args.lightweight and (args.append or args.validate_only):
        parser.error('--lightweight applies to source staging')
    if args.replace and not args.append:parser.error('--replace requires --append')
    if args.append or args.validate_only:
        tables=load_staged_tables(args.stage_dir,args.corpus);validation=validate(tables,args.corpus)
        if args.append:
            receipt=verify_stage_receipt(args.stage_dir,args.corpus,tables)
            bundle=publish_tables(tables,args.corpus,args.replace,source_receipt=receipt)
            validation["canonical_hard_bundle"]=str(bundle)
        print(json.dumps(validation,indent=2));return
    raw=args.raw_dir or ROOT/'data/raw'/args.corpus
    print(json.dumps(stage(args.corpus,raw,args.stage_dir,lightweight=args.lightweight),indent=2))


if __name__=='__main__':main()
