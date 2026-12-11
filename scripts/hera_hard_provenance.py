"""Source-backed HERA field definitions and field/scope lineage in shared HaRD.

No HERA-specific provenance table is created. Native author exports remain
unchanged; shared assertions/derivations describe real field transformations.
Only exceptional, verified changed cells receive exact-row correction records.
"""
from __future__ import annotations
import csv
import json
from collections import defaultdict
from pathlib import Path
import pyarrow as pa
import hard_data

def q(x):return "'" + str(x).replace("'","''") + "'"
def ident(x):return '"' + x.replace('"','""') + '"'
def read_csv(path):
    with path.open() as f:return list(csv.DictReader(f))
def fetch(db,sql):return db.execute(sql).fetchall()
def key(kind,*parts):return hard_data.stable_id(kind,*parts)

# Exact documented field names in the original legacy author-export adapters.
# These are source field mappings, not claims that every HERA measure is
# universally interchangeable or that author-derived eye events are raw samples.
AUTHOR_EYE_FIELDS={
    "provo":{
        "file":"data/raw/provo/Provo_Corpus-Eyetracking_Data.csv",
        "origin":{"ffd":"IA_FIRST_FIXATION_DURATION","gd":"IA_FIRST_RUN_DWELL_TIME","gpd":"IA_REGRESSION_PATH_DURATION",
                  "trt":"IA_DWELL_TIME","nfix":"IA_FIXATION_COUNT","skip":"IA_SKIP","reg_in":"IA_REGRESSION_IN",
                  "reg_out":"IA_REGRESSION_OUT","first_run_nfix":"IA_FIRST_RUN_FIXATION_COUNT"},
        "harmonised":{"ffd":"positive durations; progressive first visit only",
                       "gd":"positive durations; progressive first visit only",
                       "gpd":"positive durations; progressive first visit only"}},
    "teco":{
        "file":"data/raw/teco/wordmeasure_v1.csv",
        "origin":{"ffd":"ffd","gd":"gd","gpd":"rpd","trt":"tfd","nfix":"nfix","skip":"skip","reg_in":"regin"},
        "harmonised":{"ffd":"progressive first visit only","gd":"progressive first visit only","gpd":"progressive first visit only"}},
    "emtec":{
        "file":"data/raw/emtec/reading_measures.csv",
        "origin":{"ffd":"FFD","gd":"FPRT","gpd":"RPD_inc","trt":"TFT","nfix":"TFC","skip":"FPF","reg_in":"TRC_in","reg_out":"FPReg"},
        "harmonised":{"ffd":"positive duration; progressive first visit only","gd":"positive duration; progressive first visit only",
                       "gpd":"positive duration; progressive first visit only","skip":"1-FPF",
                       "reg_in":"TRC_in > 0; binary regression-in indicator"}},
    "ucl":{
        "file":"data/raw/ucl/eyetracking.RT.txt",
        "origin":{"ffd":"RTfirstfix","gd":"RTfirstpass","gpd":"RTgopast","skip":"RTfirstfix"},
        "harmonised":{"ffd":"positive duration; progressive first visit only","gd":"positive duration; progressive first visit only",
                       "gpd":"positive duration; progressive first visit only","skip":"RTfirstfix == 0; binary skip indicator"}},
    "spacing":{
        "file":"3be4w_cfc10848481a.csv","native_key":"3be4w_cfc10848481a",
        "origin":{"ffd":"IA_FIRST_FIXATION_DURATION","gd":"IA_FIRST_RUN_DWELL_TIME","trt":"IA_DWELL_TIME",
                  "skip":"IA_SKIP","reg_in":"IA_REGRESSION_IN"},
        "harmonised":{"ffd":"IA_SKIP == 0; source positive first fixation retained on progressive visit",
                       "gd":"IA_SKIP == 0; source first-run dwell retained on progressive visit"}},
}

def add_provenance(common, db, paths, cols, dsrows, srcmap, revision,
                   manifest_source, source_access, public, root, dataset, projected_source):
    """Attach only source-supported, actually present HERA field lineage."""
    root=Path(root);pb=hard_data.ProvenanceBuilder(common)
    sources={r["source_id"]:r for r in common["sources"]}
    artifacts={}
    def artifact(rel,kind="code_definition",title=None,sha=None):
        p=root/rel
        if sha is None:
            if not p.is_file():return None
            sha=hard_data.file_sha256(p)
        marker=(str(rel),kind,sha)
        if marker not in artifacts:
            sid=key("hera-provenance-artifact",str(rel),kind,sha)
            row=dict(source_id=sid,source_type=kind,title=title or str(rel),local_ref=str(rel),sha256=sha,access=source_access)
            common["sources"].append(row);sources[sid]=row;artifacts[marker]=sid
        return artifacts[marker]
    def source_ref(c,rel,native_key=None):
        # Prefer the existing actual file key and exact checksum; legacy
        # source references establish a locator, not a newly verified byte hash.
        matches=[sid for (cc,k),sid in srcmap.items() if cc==c and
                 (k==native_key or k==rel or Path(str(k)).name==Path(rel).name)]
        if len(set(matches))==1:return matches[0]
        sid=key("hera-source-field-reference",c,rel)
        if sid not in sources:
            row=dict(source_id=sid,source_type="source_reference",dataset_id=dataset(c),
                title=Path(rel).name,local_ref=rel,access=source_access)
            common["sources"].append(row);sources[sid]=row
            common["source_links"].append(dict(from_source_id=projected_source(c,revision),to_source_id=sid,relation="IsDerivedFrom"))
        return sid
    def source_field(table,field,sid,where,origin,scope=None,**kwargs):
        return hard_data.declare_source_field(pb,entity_table=table,field_name=field,source_id=sid,
            where=where,origin=origin,scope=scope,**kwargs)
    def derive(table,fields,activity,inputs,code,params,scope=None,key=None):
        inputs=[x for x in inputs if x is not None]
        if not fields or not inputs:return None
        return hard_data.declare_derivation(pb,activity_type=activity,entity_table=table,fields=fields,
            inputs=inputs,scope=scope,key=key,software="HERA",code_source_id=code,parameters=params)
    def inp(sid,locator,selection=None):
        if not sid:return None
        a={"source_id":sid,"locator":locator}
        if selection is not None:a["selection"]=selection
        return a
    def has(table,field):return table in paths and field in cols[table]
    value_cache={}
    def any_value(table,field):
        if not has(table,field):return False
        if table=="word_lexicon_en" and table not in value_cache:
            fs=sorted(cols[table]); counts=fetch(db,"SELECT "+",".join(f"count({ident(f)})" for f in fs)+" FROM old_"+table)[0]
            value_cache[table]=dict(zip(fs,counts))
        if table in value_cache:return bool(value_cache[table].get(field,0))
        return bool(fetch(db,f"SELECT 1 FROM old_{table} WHERE {ident(field)} IS NOT NULL LIMIT 1"))
    def code(path):return artifact(path)
    fieldbook="analyses/coverage/data/field_dictionary.csv"
    book=artifact(fieldbook,"field_dictionary","HERA measure dictionary")
    if not book:raise ValueError("HERA measure dictionary is required for provenance")
    dictionary=[r for r in read_csv(root/fieldbook) if has(r["source_table"],r["field"])]
    schema_book_path="docs/schema-dictionary.md"
    schema_book=artifact(schema_book_path,"field_dictionary","HERA native scientific column definitions")
    comments={};table=None
    if schema_book:
        for line in (root/schema_book_path).read_text().splitlines():
            if line.startswith("## "):table=line[3:].strip()
            elif table and line.startswith("| ") and line.endswith(" |"):
                parts=line[2:-2].split(" | ",2)
                if len(parts)==3 and parts[0] not in {"Column","---"}:comments[table,parts[0]]=parts[2]
    # Include the source identity fields whose separate semantics matter when
    # aligning text, reader, observation grain and experimental condition.
    extra={
        "source_text_id":("Original source text label",None),
        "source_word_pos":("Original source word position",None),
        "word_pos":("Canonical source-aligned word position",None),
        "word":("Source word or interest-area label",None),
        "word_key":("HERA lexical lookup key",None),
        "rep_index":("Within-reader/document lexical encounter number","count"),
        "ffd_lt80":("First-entry fixation shorter than 80 ms","0/1"),
        "condition":("Source experimental condition label",None),
        "observation_grain":("Native observation grain",None),
    }
    for field,(name,unit) in extra.items():
        if has("reading_events",field):dictionary.append(dict(source_table="reading_events",field=field,full_name=name,unit=unit,family="Source interpretation"))
    # Distinguish actual available data from a nullable column in the physical
    # schema. One grouped scan per domain table, not one scan per field.
    by_table=defaultdict(list)
    for r in dictionary:by_table[r["source_table"]].append(r)
    observed={}
    for table,fields in by_table.items():
        scope="corpus" if "corpus" in cols[table] else "study_id" if "study_id" in cols[table] else None
        if not scope:continue
        names=list(dict.fromkeys(r["field"] for r in fields))
        aggregates=",".join(f"count({ident(n)})" for n in names)
        for row in fetch(db,f"SELECT {ident(scope)},{aggregates} FROM old_{table} GROUP BY 1"):
            c=row[0]
            if c not in dsrows:continue
            for f,n in zip(names,row[1:]):
                if n:observed[c,table,f]=int(n)
    known=set();global_derived=set();field_ids={}
    pupil_z_scope=set()
    if has("token_spatial_pupil","pupil_xy_resid") and has("token_spatial_pupil","pupil_xy_method"):
        for c,n,verified in fetch(db,"SELECT corpus,count(pupil_xy_resid),count(pupil_xy_resid) FILTER(WHERE pupil_xy_method='reader_trial_intercepts_xy_quadratic_time_z_units') FROM old_token_spatial_pupil GROUP BY 1"):
            if n and n==verified:pupil_z_scope.add(c)
    spatial_code=code("scripts/spatial_common.py")
    legacy_code=code("scripts/07_build_events.py")
    spacing_code=code("scripts/adapters/spacing.py")
    builder_code=code("scripts/build_hera_hard.py")
    # Dictionary definitions use the established native scientific semantics;
    # source fields with unknown lineage are explicitly not labelled raw.
    for r in dictionary:
        table=r["source_table"];old=r["field"];field="native_condition" if table=="reading_events" and old=="condition" else old
        for c in dsrows:
            if (c,table,old) not in observed:continue
            unit=r.get("unit") or None
            description=comments.get((table,old),r["full_name"]+"; "+r.get("family",""))
            if table=="outcomes" and old=="value":
                unit=None;description="Source outcome on the unit of its linked measurement; no universal outcome scale."
            if table=="token_spatial_pupil" and old=="landing_pos_rel":
                unit="proportion";description="Relative first-landing position within the interest area, retained only in [0,1]."
            if table=="token_spatial_pupil" and old=="pupil_xy_resid":
                unit="z score" if c in pupil_z_scope else None
                description="Within-reader/trial pupil-z residual after quadratic XY and time adjustment; not a calibrated optical correction." if c in pupil_z_scope else "Spatially adjusted pupil residual; unit/processing lineage unresolved for this source scope."
            fid=hard_data.define_field(pb,dataset_id=dataset(c),entity_table=table,field_name=field,
                source_id=schema_book if (table,old) in comments else book,long_name=r["full_name"],description=description,units=unit,
                source_file=schema_book_path if (table,old) in comments else fieldbook,evidence_tier="native_definition")
            field_ids[c,table,old]=fid
            if table=="token_spatial_pupil" and old=="pupil_xy_resid" and spatial_code and c in pupil_z_scope:
                # Correct a genuine older dictionary-unit mistake without
                # changing the physiological measurements or the source file.
                hard_data.declare_source_field(pb,entity_table="field_definitions",field_name="units",source_id=book,
                    where="field_dictionary.csv: token_spatial_pupil.pupil_xy_resid",
                    origin="correction_evidence",key={"field_id":fid},original_value="source pupil unit")
                derive("field_definitions","units","corrected",[
                    inp(book,"original dictionary unit"),inp(spatial_code,"pupil_transform: regress trial-standardised pupil_z")],
                    spatial_code,{"correction":"Residual is in z units, not original pupil units"},key={"field_id":fid})
    # Native key assembly is a shared archive operation, not a scientific
    # transformation of source measurement values.
    if builder_code and "reading_events" in paths:
        keys=["dataset_id","dataset_version_id"]+[out for native,out in (("event_id","reading_event_id"),("subj","participant_record_id"),("source_id","source_id"),("design_id","observation_unit_id")) if has("reading_events",native)]
        derive("reading_events",keys,
            "harmonised",[inp(manifest_source,"Native reading-event identifiers, participant keys and source context")],
            builder_code,{"operation":"Scoped canonical foreign-key mapping; source observation remains separate"})
    if builder_code and any_value("reading_events","observation_grain"):
        derive("reading_events","observation_grain","harmonised",[inp(manifest_source,"Native source observation level: word, target word, region, passage, or source event")],builder_code,
               {"operation":"Retain source adapter observation-grain classification, not a common interchangeable token measure"})
        global_derived.add(("reading_events","observation_grain"))
    for c,m in AUTHOR_EYE_FIELDS.items():
        if c not in dsrows:continue
        sid=source_ref(c,m["file"],m.get("native_key"));src_code=spacing_code if c=="spacing" else legacy_code
        scope={"dataset_id":dataset(c)}
        for field,original in m["origin"].items():
            if (c,"reading_events",field) not in observed:continue
            source_field("reading_events",field,sid,f"Author interest-area export column {original}",
                         "source_derived",scope)
            known.add((c,"reading_events",field))
            if field in m["harmonised"] and src_code:
                derive("reading_events",field,"harmonised",[inp(sid,"Native field "+original)],src_code,
                       {"mapping":m["harmonised"][field],"unit":"ms" if field in {"ffd","gd","gpd"} else "0/1"},scope)
        if c=="spacing":
            for field,original in (("word","target"),("native_condition","condition")):
                old="condition" if field=="native_condition" else field
                if (c,"reading_events",old) in observed:
                    source_field("reading_events",field,sid,"Source column "+original,"source_recorded",scope)
                    known.add((c,"reading_events",old))
        if c=="provo":
            if (c,"reading_events","source_word_pos") in observed:
                source_field("reading_events","source_word_pos",sid,"Source Word_Number, preserved before canonical alignment","source_recorded",scope)
                known.add((c,"reading_events","source_word_pos"))
            if (c,"reading_events","word_pos") in observed and legacy_code:
                evidence=artifact("analyses/errata/cases/HERA-E0037.md","correction_evidence")
                derive("reading_events","word_pos","harmonised",[inp(sid,"IA_ID; Word_Number preserved in source_word_pos"),inp(evidence,"HERA-E0037: missing/repeated Word_Number")],legacy_code,
                       {"mapping":"Use author IA_ID as canonical position; original Word_Number remains source_word_pos"},scope)
                known.add((c,"reading_events","word_pos"))
    # Same output field, genuinely different origin: SBSAT reading durations
    # are calculated by HERA from the author's ordered fixation export.
    if "sbsat" in dsrows and legacy_code:
        c="sbsat";scope={"dataset_id":dataset(c)}
        sid=source_ref(c,"data/raw/sbsat/18sat_fixfinal.csv")
        fields=[f for f in ("ffd","gd","gpd","ffd_entry","gd_entry","gpd_entry","nfix","first_run_nfix","trt","skip","reg_in","reg_out") if (c,"reading_events",f) in observed]
        derive("reading_events",fields,"derived",[inp(sid,"CURRENT_FIX_INTEREST_AREA_ID, CURRENT_FIX_DURATION; ordered source fixations")],legacy_code,
            {"operation":"sbsat_measures: aggregate native fixation sequence into word measures, classify progressive vs later entry"},scope)
        known.update((c,"reading_events",f) for f in fields)
    for c in ("meco_l1","meco_l2"):
        if c not in dsrows or not legacy_code:continue
        scope={"dataset_id":dataset(c)};src=projected_source(c,revision)
        if (c,"reading_events","source_text_id") in observed:
            source_field("reading_events","source_text_id",src,"Native source text label retained before relabelling","source_recorded",scope)
            known.add((c,"reading_events","source_text_id"))
        if has("reading_events","text_id") and any_value("reading_events","text_id"):
            evidence=artifact("analyses/errata/cases/HERA-E0033.md","correction_evidence")
            derive("reading_events","text_id","harmonised",[inp(src,"Original source_text_id and ordered word sequence"),inp(evidence,"HERA-E0033: source trial label differs from text actually read")],legacy_code,
                {"mapping":"Relabel to matching text sequence only where source label disagrees; original remains source_text_id"},scope)
    # Archive-generated lexical and behavioural features are identifiable even
    # if the original source's eye-movement processing is not fully resolved.
    common_code=code("scripts/adapters/common.py")
    for field,params in (
        ("word_key",{"operation":"Normalise word to lexical lookup key; case and edge punctuation; original word preserved"}),
        ("rep_index",{"operation":"Count encounters by reader, document and word key in reading order; first=1"}),
        ("ffd_lt80",{"operation":"Indicator of first-entry fixation duration below 80 ms, null if absent"})):
        if any_value("reading_events",field):
            use=common_code if field=="word_key" else legacy_code
            if use:
                derive("reading_events",field,"harmonised" if field=="word_key" else "derived",
                    [inp(manifest_source,"Native reading observations; "+("word" if field=="word_key" else "ordered reader/document/word observations" if field=="rep_index" else "ffd_entry"))],
                    use,params)
                global_derived.add(("reading_events",field))
    if spatial_code and "token_spatial_pupil" in paths:
        for field,params in (
            ("pupil_z",{"operation":"Positive pupil_mean standardised within reader, trial and text; nonfinite z withheld"}),
            ("second_pass_dur",{"operation":"0 when never fixated; total dwell after a delayed first entry; otherwise max(trt-gd,0) for progressive visit"}),
        ):
            if any_value("token_spatial_pupil",field):
                derive("token_spatial_pupil",field,"derived",[inp(manifest_source,"Native pupil/reading measures used by spatial_common")],spatial_code,params)
                global_derived.add(("token_spatial_pupil",field))
        if any_value("token_spatial_pupil","pupil_xy_resid") and has("token_spatial_pupil","pupil_xy_method"):
            method="reader_trial_intercepts_xy_quadratic_time_z_units"
            if fetch(db,f"SELECT 1 FROM old_token_spatial_pupil WHERE pupil_xy_method={q(method)} AND pupil_xy_resid IS NOT NULL LIMIT 1"):
                derive("token_spatial_pupil","pupil_xy_resid","derived",[inp(manifest_source,"pupil_z; XY; native pupil time or word position fallback")],spatial_code,
                       {"operation":"Within-reader regression of trial-centred pupil z on quadratic XY and time, minimum 30 valid observations and residual df check","unit":"z score","interpretation":"statistical nuisance residual, not optical calibration"},
                       {"pupil_xy_method":method})
                known.update((c,"token_spatial_pupil","pupil_xy_resid") for c in pupil_z_scope)
    nlp=code("scripts/23_build_token_syntax.py") or code("scripts/adapters/nlp.py")
    stage_nlp=code("scripts/adapters/nlp.py")
    lm=code("scripts/23a_surprisal_texts.py") or code("scripts/adapters/language_model.py")
    multiscale_lm=code("scripts/23b_multiscale_surprisal.py") or lm
    stage_lm=code("scripts/adapters/language_model.py")
    for field,use,params in (
        ("word_len",nlp,{"operation":"Character count of the displayed word"}),
        ("word_zipf",nlp,{"operation":"Language-keyed lexical lookup from word_norms_multilingual.zipf_wordfreq"}),
        ("upos",nlp,{"operation":"HERA linguistic annotation, not a source response"}),
        ("lemma_key",nlp,{"operation":"HERA linguistic lemma annotation"}),
        ("surprisal_doc",lm,{"operation":"HERA model token surprisal in document context; model and status remain native fields"}),
        ("surprisal_sent",multiscale_lm,{"operation":"HERA model token surprisal in sentence context"}),
        ("surprisal_w5",multiscale_lm,{"operation":"HERA model token surprisal in five-word context"}),
    ):
        if use and any_value("text_tokens",field):
            derive("text_tokens",field,"derived",[inp(manifest_source,"Text observations and lexical/model inputs retained in native data"),inp(stage_lm if field.startswith("surprisal") else stage_nlp,"Normal source-adapter annotation path")],use,params)
            global_derived.add(("text_tokens",field))
    # Reader summaries and reconstructed text are archive-owned derived
    # measurements at reader or text grain, not additional source observations.
    profile=code("scripts/sl1068_enrich_profiles_spatial.py")
    lightweight=code("scripts/adapters/enrichment.py")
    if "reader_profiles" in paths:
        fields=sorted(f for f in cols["reader_profiles"] if (f.endswith(("_mean","_sd")) or f.startswith("n_")) and any_value("reader_profiles",f))
        if fields and profile:
            derive("reader_profiles",fields,"derived",[inp(manifest_source,"Native reader-level summaries of reading observations"),inp(lightweight,"Source-only adapter summary path")],profile,
                {"operation":"HERA reader/text-language/status summaries; exact eligibility and model-adjustment variants follow the native profile field definitions; not raw measurements"})
    if lightweight and has("texts","reconstructed_text") and has("texts","reconstruction_source"):
        method="reading_events:source_position"
        if fetch(db,f"SELECT 1 FROM old_texts WHERE reconstruction_source={q(method)} AND reconstructed_text IS NOT NULL LIMIT 1"):
            derive("texts","reconstructed_text","derived",[inp(manifest_source,"Ordered, unambiguous displayed word observations")],lightweight,
                {"operation":"Join positioned words only when text reconstruction is unambiguous; nonword grains withheld"},
                {"reconstruction_source":method})
    design=code("scripts/adapters/design_links.py")
    if design and "trial_designs" in paths:
        derive("observation_units","native_record_key","harmonised",[inp(manifest_source,"Native source trial identifiers; no invented timestamp")],builder_code,
               {"operation":"Canonical trial context from source design key"},{"unit_kind":"trial"})
    if "outcomes" in paths and any_value("outcomes","value") and builder_code:
        derive("outcomes","value","harmonised",[inp(manifest_source,"Native outcome value and linked source measurement unit")],builder_code,
               {"operation":"Retain finite source-scale number without standardisation; nonfinite source values remain in native outcome details"})
    for c in dsrows:
        if (c,"assessments","score") in observed:
            sid=projected_source(c,revision);scope={"dataset_id":dataset(c)}
            source_field("assessments","score",sid,"Source-reported assessment score; source_field/source_table/source_value_json preserve the original scalar","source_reported",scope)
            known.add((c,"assessments","score"))
            assessment_code=code("scripts/sl939_build_people.py") or code("scripts/adapters/design_links.py")
            if assessment_code:derive("assessments","score","harmonised",[inp(sid,"Original source_value_json and documented source score scale")],assessment_code,{"operation":"Parse source numeric scalar without score rescaling"},scope)
    # Source appearance alone does not establish acquisition or processing
    # history. Unresolved origin stays explicit rather than guessed.
    for c,table,field in field_ids:
        if (c,table,field) in known or (table,field) in global_derived or table=="outcomes":continue
        target="native_condition" if table=="reading_events" and field=="condition" else field
        source_field(table,target,projected_source(c,revision),f"Native HERA {table}.{field}; original acquisition/processing lineage not yet resolved",
                     "source_unspecified",{"dataset_id":dataset(c)})
    # Actual spelling-test and aggregate dwell source fields retain distinct
    # measurement scopes despite sharing the canonical numeric outcome column.
    if "spacing" in dsrows and "outcomes" in paths:
        for m,name,sid in fetch(db,"SELECT DISTINCT measurement_id,outcome_name,source_id FROM outcomes_map WHERE c='spacing'"):
            original={"orthographic_accuracy":"Correct (source post-test accuracy)","author_aggregate_learning_dwell":"TRT (author aggregate exposure dwell; not a new reading exposure)"}.get(name)
            if original:source_field("outcomes","value",sid,original,"source_derived",{"measurement_id":m,"source_id":sid})
        if "outcome_links" in paths and spacing_code:
            # Link field identity is archive-derived; the links do not add
            # independent post-test observations. Native linkage evidence stays.
            for sid, in fetch(db,"SELECT DISTINCT source_id FROM outcomes_map WHERE c='spacing'"):
                if fetch(db,"SELECT 1 FROM links_canonical WHERE source_id="+q(sid)+" LIMIT 1"):
                    dc=code("scripts/adapters/design_links.py")
                    if dc:derive("outcome_links",["outcome_id","observation_unit_id","relation"],"derived",[inp(sid,"Source participant, item and condition")],
                        dc,{"operation":"Match unique test outcome to its source item exposures; link is applicability, not replication"},{"source_id":sid})
    # External lexical resources versus HERA's own empirical word estimates.
    lexical=code("scripts/30_word_lexicon_en.py");eye=code("scripts/24_eye_lexicon.py")
    provenance_path="archive/reports/tables/word_lexicon_en_provenance.json"
    provenance=artifact(provenance_path,"source_evidence","Historical English lexicon exact input hashes")
    historic_hashes=json.loads((root/provenance_path).read_text())["sources_sha256"] if provenance else {}
    def historic_ref(rel):
        return artifact(rel,"historical_artifact_reference",sha=historic_hashes[rel]) if rel in historic_hashes else None
    if "word_lexicon_en" in paths:
        global_fields=cols["word_lexicon_en"]
        eye_fields=sorted(f for f in global_fields if f.startswith("eye_"))
        # Public source projection deliberately withholds pooled empirical values.
        if eye_fields and any(fetch(db,"SELECT 1 FROM old_word_lexicon_en WHERE "+" OR ".join(ident(f)+" IS NOT NULL" for f in eye_fields)+" LIMIT 1")):
            regular=[f for f in eye_fields if "_sfd_" not in f];sfd=[f for f in eye_fields if "_sfd_" in f]
            common_inputs=[inp(provenance,"Recorded exact historical source hashes"),inp(historic_ref("data/parquet/reading_events.parquet"),"Historical English reading observations, not the current 74-component archive")]
            if eye and regular:
                derive("word_reading_estimates_en",regular,"derived",common_inputs+[inp(historic_ref("data/parquet/eye_word_norms_en.parquet"),"Historical word estimates")],eye,
                    {"analysis":"English eye lexicon; L1/L2 separately; practice and rereading excluded; at least 15 observations; reader/corpus centring, empirical Bayes and length-frequency residual variants; not crossed item model; retained historical estimates, not recomputed on current archive"})
            if lexical and sfd:
                derive("word_reading_estimates_en",sfd,"derived",common_inputs,lexical,
                    {"analysis":"Raw single first-pass fixation duration: ffd when skip=0 and first_run_nfix=1; at least 15 eligible observations; L1/L2 separately; retained historical estimates"})
        # Named resource prefixes have documented original artifact, even
        # though the bytes need not be re-downloaded to query a retained value.
        for prefix,rel in (
            ("prevalence","data/raw/norms/lexicon_en/prevalence.xlsx"),
            ("prev_","data/raw/norms/lexicon_en/prevalence.xlsx"),
            ("blp_","data/raw/norms/lexicon_en/blp-items.txt"),
            ("elp_nmg_","data/raw/norms/elp/lexicon_allMetrics.csv"),
            ("lsn_","data/raw/norms/lexicon_en/lancaster.csv"),
        ):
            sid=historic_ref(rel)
            if not sid:continue
            for f in sorted(x for x in global_fields if x.startswith(prefix) and any_value("word_lexicon_en",x)):
                source_field("word_lexicon_en",f,sid,"Original external lexical norm/measurement retained under word_key","source_derived")
    # Word frequency and pronunciation resources have their own recorded
    # provenance, separate from native reading measurements.
    evidence_path="sources/licensing/reference-resources/evidence.json"
    evidence=artifact(evidence_path,"source_evidence","Verified wordfreq and CMUdict reference evidence")
    if evidence:
        recs=json.loads((root/evidence_path).read_text())["records"]
        wordfreq=next((r for r in recs if r.get("resource")=="wordfreq"),None)
        cmu=next((r for r in recs if r.get("archive_member")=="cmudict/data/cmudict.dict"),None)
        wf=None;cm=None
        if wordfreq:
            wf=key("hera-reference-resource","wordfreq",wordfreq["version"],wordfreq["upstream_commit"])
            row=dict(source_id=wf,source_type="reference_resource",title="wordfreq "+wordfreq["version"],
                     url="https://github.com/rspeer/wordfreq/tree/"+wordfreq["upstream_commit"],revision=wordfreq["upstream_commit"],licence="CC-BY-SA-4.0",access=source_access)
            if wf not in sources:common["sources"].append(row);sources[wf]=row
        if cmu:
            cm=key("hera-reference-resource","cmudict",cmu["version"],cmu["archive_sha256"])
            row=dict(source_id=cm,source_type="reference_resource",title="CMUdict "+cmu["version"],
                     url=cmu["source_url"],revision=cmu["version"],sha256=cmu["archive_sha256"],access=source_access)
            if cm not in sources:common["sources"].append(row);sources[cm]=row
        for table,script in (("word_norms_multilingual","scripts/23_multilingual_norms.py"),("word_lexicon_en","scripts/09_word_norms.py")):
            use=code(script)
            if wf and use and any_value(table,"zipf_wordfreq"):
                source_field(table,"zipf_wordfreq",wf,"External wordfreq lexical-frequency estimate","source_derived")
                derive(table,"zipf_wordfreq","derived",[inp(wf,"zipf_frequency(word,language)"),inp(evidence,"Recorded resource version and notice")],use,
                       {"operation":"Lookup external language-specific Zipf frequency for HERA vocabulary, not measured reader frequency"})
        if "word_norms_multilingual" in paths:
            use=code("scripts/23_multilingual_norms.py")
            if use:
                for fields,params in ((["n_chars"],{"operation":"Character count of vocabulary key"}),
                    (["old20","n_lev1"],{"operation":"Orthographic neighbour distance/count within the language-specific HERA reference vocabulary, not a source reading measure"})):
                    fields=[f for f in fields if any_value("word_norms_multilingual",f)]
                    derive("word_norms_multilingual",fields,"derived",[inp(manifest_source,"Language-specific vocabulary keys")],use,params)
        if cm and lexical and "word_lexicon_en" in paths:
            rime_fields=sorted(f for f in cols["word_lexicon_en"] if f.startswith("rime_consistency") and any_value("word_lexicon_en",f))
            if rime_fields:
                derive("word_lexicon_en",rime_fields,"derived",[inp(cm,"cmudict/data/cmudict.dict; dictionary SHA256 "+cmu["dictionary_sha256"]),inp(evidence,"Verified resource evidence"),inp(historic_ref("data/parquet/word_norms_en.parquet"),"SUBTLEX frequency weights")],lexical,
                       {"operation":"CMUdict pronunciation/rime consistency, lexical frequency weighted"})
    cog=code("scripts/hera_multiling_cognate_norms.py")
    if cog and "cognate_similarity_l1_en" in paths:
        for label,ref,licence in fetch(db,"SELECT DISTINCT source,source_url,licence FROM old_cognate_similarity_l1_en"):
            sid=key("hera-lexical-resource",label,ref,licence)
            if sid in sources:
                if has("cognate_similarity_l1_en","equivalent"):source_field("cognate_similarity_l1_en","equivalent",sid,"Original dictionary translation entry; source lexical key retained","source_reported",{"source_id":sid})
                if has("cognate_similarity_l1_en","source_id"):source_field("cognate_similarity_l1_en","lexicon_record_id",sid,"Original dictionary entry/sense key","source_recorded",{"source_id":sid})
        fields=[f for f in ("orthographic_similarity","phonological_similarity","english_ipa","l1_ipa","is_cognate_candidate") if any_value("cognate_similarity_l1_en",f)]
        derive("cognate_similarity_l1_en",fields,"derived",[inp(manifest_source,"Source dictionary translation candidates and lexical forms")],cog,
            {"operation":"HERA string and phonological similarity; threshold heuristic for candidate only, not validated cognate labels"})
    corrections=duration_corrections(common,pb,db,paths,cols,dsrows,root,artifact,derive)
    return {"defined_dataset_fields":len(field_ids),"explicit_source_or_scoped_derivations":len(known),
            "duration_corrections":corrections}

def duration_corrections(common,pb,db,paths,cols,dsrows,root,artifact,derive):
    """Exact original values only for the source keys still present and withheld."""
    rel="archive/reports/tables/hera74_qc/duration_repairs.csv";p=root/rel
    if "reading_events" not in paths or not p.is_file():return {"matched":0,"source_ledger_available":False}
    required={"event_id","corpus","source_id","source_row"}
    if not required<=cols["reading_events"]:return {"matched":0,"source_ledger_available":True}
    ledger=[]
    for i,r in enumerate(read_csv(p),start=2):
        field=r["withheld_column"];upstream=r["rule"].split("<=")[0].strip()
        if r["corpus"] not in dsrows or field not in cols["reading_events"] or upstream not in cols["reading_events"]:continue
        ledger.append(dict(line=i,corpus=r["corpus"],event_id=int(r["event_id"]),
            source_id=r["source_id"] or None,source_row=int(r["source_row"]) if r["source_row"] else None,
            field=field,upstream_field=upstream,rule=r["rule"],
            upstream=float(r["upstream_value"]),original=float(r["original_value"])))
    if not ledger:return {"matched":0,"source_ledger_available":True,"scoped_ledger_rows":0}
    db.register("duration_correction_ledger",pa.Table.from_pylist(ledger))
    fields=sorted({r["field"] for r in ledger});uppers=sorted({r["upstream_field"] for r in ledger})
    target="case "+ " ".join(f"when l.field={q(f)} then cast(r.{ident(f)} AS DOUBLE)" for f in fields)+" end"
    upstream="case "+ " ".join(f"when l.upstream_field={q(f)} then cast(r.{ident(f)} AS DOUBLE)" for f in uppers)+" end"
    rows=fetch(db,f"""SELECT l.line,l.event_id,l.field,l.rule,l.upstream,l.original,{target} AS current_value,{upstream} AS current_upstream
        FROM duration_correction_ledger l JOIN old_reading_events r
          ON r.corpus=l.corpus AND r.event_id=l.event_id AND r.source_id IS NOT DISTINCT FROM l.source_id
           AND r.source_row IS NOT DISTINCT FROM l.source_row""")
    # No new participant metadata is emitted. Public source scope was rights-
    # selected before this step; excluded source rows never enter assertions.
    verified=[r for r in rows if r[6] is None and (r[7] is None or abs(r[7]-r[4])<1e-4)]
    if not verified:return {"matched":0,"source_ledger_available":True,"scoped_ledger_rows":len(ledger)}
    sid=artifact(rel,"correction_evidence","HERA-E0035 exact duration-cell repair ledger")
    code=artifact("scripts/repair_release_qc.py")
    for line,event_id,field,rule,upstream,original,_,_ in verified:
        k={"reading_event_id":event_id}
        hard_data.declare_source_field(pb,entity_table="reading_events",field_name=field,source_id=sid,
            where=f"duration_repairs.csv row {line}: {rule}",origin="correction_evidence",key=k,
            quote=f"Original {field}={original} ms; upstream duration={upstream} ms; downstream cell withheld.",
            original_value=original)
        derive("reading_events",field,"corrected",[{"source_id":sid,"locator":"HERA-E0035 repair ledger; exact source row in correction assertion"}],code,
            {"operation":"Withhold inconsistent downstream duration without dropping observation","rule":rule,"tolerance_ms":1.0},key=k)
    return {"matched":len(verified),"source_ledger_available":True,"scoped_ledger_rows":len(ledger)}
