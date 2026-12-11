"""Source-keyed design/outcome links for the authorised ingestion batch."""
import hashlib
import json
from pathlib import Path
import polars as pl
DK=['corpus','subj','session_id','trial_id','doc_id']


def designs(events, *, native_trial_ids=False):
    if native_trial_ids:
        # Original author exports sometimes already contain a stable
        # participant/session/trial identifier. Retain that source identity
        # rather than hashing row-specific lexical-position identifiers.
        if events['trial_id'].null_count() or events['trial_id'].n_unique()!=events.select(
                'corpus','subj','session_id','trial_id').unique().height:
            raise ValueError('Native trial identifiers must be complete and unique per design')
        keys=events.group_by(['corpus','subj','session_id','trial_id'],maintain_order=True).agg(
            pl.col('doc_id').drop_nulls().unique().alias('_docs'),
            pl.col('text_id').drop_nulls().unique().alias('_texts'),
            pl.col('condition').drop_nulls().first(),
            pl.col('goal').drop_nulls().first(),
            pl.col('phase').drop_nulls().first(),
            pl.col('practice').drop_nulls().first())
        rows=[]
        for row in keys.to_dicts():
            docs=row.pop('_docs')
            texts=row.pop('_texts')
            row.update(design_id=row['trial_id'],study_id=row['corpus'],participant_id=row['subj'],
                       doc_id=docs[0] if len(docs)==1 else None,
                       text_id=texts[0] if len(texts)==1 else None,
                       assignment_status='source_observed',
                       source_trial_order=row['trial_id'])
            rows.append(row)
        d=pl.DataFrame(rows,infer_schema_length=None)
        return events.with_columns(design_id=pl.col('trial_id')), d
    keys=events.group_by(DK,maintain_order=True).agg(pl.col('text_id').drop_nulls().unique().alias('_texts'),pl.col('condition').drop_nulls().first(),pl.col('goal').drop_nulls().first(),pl.col('phase').drop_nulls().first(),pl.col('practice').drop_nulls().first())
    rows=[]
    for r in keys.to_dicts():
        texts=r.pop('_texts');r.update(design_id=r['corpus']+':'+hashlib.sha256(json.dumps([r[k] for k in DK],ensure_ascii=False).encode()).hexdigest()[:24],
            study_id=r['corpus'],participant_id=r['subj'],text_id=texts[0] if len(texts)==1 else None,assignment_status='source_observed',source_trial_order=r['trial_id'])
        rows.append(r)
    d=pl.DataFrame(rows,infer_schema_length=None)
    # All-null session or trial keys otherwise infer a Null dtype and fail an
    # otherwise well-defined source-key join on independently staged studies.
    d=d.with_columns([pl.col(key).cast(events.schema[key]) for key in DK])
    events=events.drop('design_id').join(d.select(DK+['design_id']),on=DK,how='left',nulls_equal=True,validate='m:1')
    return events,d


def link_outcomes(outcomes,design,source_dirs=None):
    if not outcomes.height:return outcomes,pl.DataFrame(schema={c:pl.String for c in ['study_id','outcome_id','design_id','relation','evidence','corpus']})
    links=[]
    for (corpus,),o in outcomes.partition_by('corpus',as_dict=True).items():
        d=design.filter(pl.col('corpus')==corpus);mapping=None;relation='source_trial'
        if corpus in ['irony_adhd','content_retention']:
            mapping=d.select('subj',pl.col('trial_id').alias('item_id'),'design_id')
        elif corpus=='medical_skimming':mapping=d.select('subj',pl.col('text_id').alias('item_id'),'design_id')
        elif corpus=='mental_simulation':
            from adapters.discovery import file
            source_dir=(source_dirs or {}).get(corpus,Path('data/raw/mental_simulation'))
            raw=pl.read_csv(file(source_dir,'wordchars.csv'),separator='\t',encoding='cp1252',columns=['textid','textno'],infer_schema_length=None)
            docs=raw.unique().select(pl.col('textid').alias('doc_id'),pl.col('textno').cast(pl.String).alias('item_id'))
            mapping=d.join(docs,on='doc_id').select('subj','item_id','design_id');relation='applies_to_source_document'
        elif corpus=='spacing':
            # One post-test item can apply to several observed learning exposures.
            # Preserve the unique outcome; these are applicability links, not
            # repeated outcomes or independent post-tests.
            x=o.select('outcome_id','corpus','subj','item_id','condition').join(
                d.select('subj',pl.col('text_id').alias('item_id'),'condition','design_id'),
                on=['subj','item_id','condition'],how='inner')
            relation='applies_to_source_item_exposures'
        elif corpus=='zh_bidirectional':
            d=d.with_columns(_number=pl.col('doc_id').str.split(':').list.last())
            o=o.with_columns(_number=pl.col('item_id').str.split(':').list.first())
            x=o.select('outcome_id','corpus','subj','_number').join(d.select('subj','_number','design_id'),on=['subj','_number'],how='inner')
            mapping=None
        else:continue
        if corpus not in ('zh_bidirectional','spacing'):x=o.select('outcome_id','corpus','subj','item_id').join(mapping,on=['subj','item_id'],how='inner')
        if x.height:links.append(x.select('corpus','outcome_id','design_id').unique().with_columns(study_id=pl.col('corpus'),relation=pl.lit(relation),evidence=pl.lit('Source participant, target item and condition match; exposure links repeat applicability, not independent post-tests.' if corpus=='spacing' else 'Explicit source participant plus trial/item mapping; document links repeat applicability, not independent outcomes.')))
    result=pl.concat(links,how='diagonal_relaxed') if links else pl.DataFrame(schema={c:pl.String for c in ['study_id','outcome_id','design_id','relation','evidence','corpus']})
    one=result.group_by('outcome_id').agg(pl.col('design_id').n_unique().alias('_n'),pl.col('design_id').first()).filter(pl.col('_n')==1).drop('_n')
    outcomes=outcomes.drop('design_id',strict=False).join(one,on='outcome_id',how='left',validate='1:1').with_columns(study_id=pl.col('corpus'),participant_id=pl.col('subj'),
        linkage_status=pl.when(pl.col('design_id').is_not_null()).then(pl.lit('verified_source_design')).otherwise(pl.lit('participant_linked_document_or_item_scope')))
    return outcomes,result


def assessments(people):
    rows=[]
    for r in people.to_dicts():
        values=json.loads(r.get('attrs_json') or '{}')
        for k in ['lextale_en','l2_proficiency']:
            if r.get(k) is not None:values[k]=r[k]
        for field,value in values.items():
            if not any(s in field.lower() for s in ['dialang','lextale','proficiency','art_score','rspan','iri_','rh_q']):continue
            if value is None:continue
            numeric=isinstance(value,(int,float)) and not isinstance(value,bool)
            rows.append(dict(corpus=r['corpus'],subj=r['subj'],source_field=field,test=field,domain='source_assessment',score=float(value) if numeric else None,
                score_text=None if numeric else str(value),source_value_json=json.dumps(value,ensure_ascii=False),value_status='observed_source',value_type='numeric' if numeric else 'categorical',source_table='participants.attrs_json'))
    return pl.DataFrame(rows,infer_schema_length=None) if rows else pl.DataFrame(schema={'corpus':pl.String,'subj':pl.String,'source_field':pl.String,'score':pl.Float32})
