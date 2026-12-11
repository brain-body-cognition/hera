"""Build a canonical HERA HaRD release from a verified native source stage.

The native snapshot is an input artifact, never a second canonical output. All
published-in-this-directory common tables come directly from HaRD. Domain rows
are preserved with canonical foreign-key names. Nothing is uploaded.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, re, shutil, uuid
from pathlib import Path
from collections import defaultdict
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import hard_data
from hera_hard_provenance import add_provenance
from hera_hard_spacing_results import add_spacing_results
from hera_hard_citations import add_citations, standard_source_receipts

FINGERPRINT="a823ed8b01695088cd3f03be161bb2f81ff4bdb909647b49516d116f06610679"
HARD_DATA_SOURCE_REVISION="de435ab5d29852017e9c61abdc411386c2a9846c"
HARD_DATA_PACKAGE_VERSION="0.3.0"
HARD_DATA_SCHEMA_VERSION="0.3.0"
SHARED_OPENNEURO={"reading_brain_l1":"ds003974","reading_brain_l2":"ds003872"}
# Reading Brain neural identity crosswalk is candidate-only; do not identify a
# common BIDS participant until the source signal identity has been ratified.
UNRESOLVED_NEURAL=set(SHARED_OPENNEURO)
REPO_ROOT=Path(__file__).resolve().parents[1]
NATIVE_REQUIRED={"corpora","study_designs","participants","trial_designs","reading_events"}
COMMON_INPUT={"corpora","study_designs","participants","person_links","trial_designs","outcomes","outcome_links"}
def quote(s): return "'" + str(s).replace("'","''") + "'"
def ident(s): return '"' + str(s).replace('"','""') + '"'
def js(x): return hard_data.canonical_json(x,default=str)
key=hard_data.stable_id
digest=hard_data.file_sha256
def clean(x):
    if x is None: return None
    if isinstance(x,str) and x.strip() in ("","n/a","NA","null"):return None
    return x
def value(row,*names):
    return next((clean(row.get(n)) for n in names if clean(row.get(n)) is not None),None)
def dataset(c): return SHARED_OPENNEURO.get(c,"hera:"+str(c))
def study(c): return "hera-study:"+str(c)
def read_csv(path):
    with path.open() as f:return list(csv.DictReader(f))
def version(c,revision): return key("hera-version",c,revision)
def projected_source(c,revision): return key("hera-snapshot",c,revision)
def participant_record(c,k,revision):return key("hera-record",c,revision,str(k))
def native_source(c,k,revision):return key("hera-source",c,revision,str(k))
def trial_id(c,k):return key("hera-trial",c,str(k))
def outcome_id(c,k):return key("hera-outcome",c,str(k))
def condition_id(c,k):return key("hera-condition",c,str(k))
def assignment_id(c,k):return key("hera-assignment",c,str(k))
def membership(x):
    if not x:return None
    return x if re.fullmatch(r"sub-[A-Za-z0-9+]+",x) else "sub-"+hashlib.sha256(str(x).encode()).hexdigest()[:20]
def sex(x):
    v=str(x).casefold() if x is not None else ""
    return {"f":"female","female":"female","m":"male","male":"male","other":"other"}.get(v)
def numeric(x):
    try:
        y=float(x);return y if y>=0 and y!=float("inf") else None
    except (ValueError,TypeError):return None
def rows(db,sql):
    result=db.execute(sql)
    names=[d[0] for d in result.description]
    return [dict(zip(names,r)) for r in result.fetchall()]
def check_equal(a,b,label):
    if a!=b: raise ValueError(f"{label}: baseline={a!r}, new={b!r}")

def build(baseline,manifest_path,output,source_registry=None):
    if (hard_data.SCHEMA_FINGERPRINT, hard_data.SCHEMA_VERSION, hard_data.__version__) != (FINGERPRINT, HARD_DATA_SCHEMA_VERSION, HARD_DATA_PACKAGE_VERSION):
        raise ValueError("Wrong HaRD version/contract; install the pinned HaRD dependency")
    baseline=Path(baseline).resolve();output=Path(output).resolve()
    final_output=output
    if output.exists():raise FileExistsError(output)
    if baseline.is_relative_to(output):raise ValueError("Output cannot contain native source root")
    output=final_output.with_name(final_output.name+".building-"+uuid.uuid4().hex[:12])
    raw_manifest=json.loads(Path(manifest_path).read_text());manifest=raw_manifest.get("manifest",raw_manifest)
    revision=raw_manifest.get("revision") or manifest.get("revision")
    public=manifest.get("distribution")=="public"
    release_distribution="public" if public else "private"
    source_access=release_distribution
    if public and source_registry is not None:raise ValueError("Public projection must not ingest the private source registry")
    if not revision:raise ValueError("Need exact input release revision")
    files=baseline/"data/parquet"
    if not files.is_dir(): files=baseline/"parquet" if (baseline/"parquet").is_dir() else baseline
    if output.is_relative_to(files) or files.is_relative_to(output):raise ValueError("Keep native input tables and output separate")
    if output.is_relative_to(baseline/"data/metadata"):raise ValueError("Output cannot replace source metadata")
    paths={p.stem:p for p in files.glob("*.parquet")}
    if not NATIVE_REQUIRED<=set(paths):raise ValueError("Missing native inputs: "+str(sorted(NATIVE_REQUIRED-set(paths))))
    if "outcome_links" in paths and "outcomes" not in paths:raise ValueError("Outcome links require source outcomes")
    expected={Path(p).stem:m for p,m in manifest["files"].items() if p.startswith("data/parquet/") and p.endswith(".parquet")}
    def verify_native_inputs():
        if set(expected)!={p.stem for p in files.glob('*.parquet')}:raise ValueError("Native source inventory differs from manifest")
        for name,meta in expected.items():
            p=paths[name]
            if ("bytes" in meta and p.stat().st_size!=meta["bytes"]) or digest(p)!=meta["sha256"]:raise ValueError("Native source checksum differs: "+name)
    verify_native_inputs()
    registry=json.loads(Path(source_registry).read_text()) if source_registry else {}
    if manifest.get("source_registry_sha256") and hashlib.sha256(hard_data.canonical_json(registry).encode()).hexdigest()!=manifest["source_registry_sha256"]:raise ValueError("Source registry differs from exact stage manifest")
    census_path=REPO_ROOT/"analyses/descriptives/data/census/participant_count_by_source.csv"
    deposits_path=REPO_ROOT/"sources/study_metadata/census/experiment_corpus_map.csv"
    census={r["corpus"]:r for r in read_csv(census_path)}
    deposits={r["corpus"]:r for r in read_csv(deposits_path)}
    person_grain={c for c,r in census.items() if r["identity_scope"]=="person"}-UNRESOLVED_NEURAL
    census_dir=REPO_ROOT/"sources/study_metadata/census"
    study_register=read_csv(census_dir/"experiment_studies.csv")
    experiment_register=read_csv(census_dir/"experiment_register.csv")
    study_id_map=defaultdict(set)
    for r in experiment_register:
        for c in re.split(r"[;,| ]+",r["corpora"]):
            if c and r.get("study_id"):study_id_map[c].add(r["study_id"])
    def study(c):
        ids=study_id_map.get(c,set())
        return "hera-study:"+next(iter(ids)) if len(ids)==1 else "hera-scope:"+c
    db=duckdb.connect()
    db.execute("SET threads=2")
    db.execute("SET memory_limit='2GB'")
    for name,path in paths.items():db.execute(f"CREATE VIEW old_{name} AS SELECT * FROM read_parquet({quote(path)})")
    # Optional source tables can be genuinely unavailable for a new adapter.
    # Empty internal views permit one mapping; no source rows are fabricated.
    optional_shapes={"outcomes":{"study_id":"VARCHAR","corpus":"VARCHAR","subj":"VARCHAR","participant_id":"VARCHAR","design_id":"VARCHAR","session_id":"VARCHAR","source_id":"VARCHAR","outcome_id":"VARCHAR","outcome_name":"VARCHAR","outcome_unit":"VARCHAR","linkage_status":"VARCHAR","value":"DOUBLE","response_text":"VARCHAR"},"outcome_links":{"study_id":"VARCHAR","corpus":"VARCHAR","outcome_id":"VARCHAR","design_id":"VARCHAR","relation":"VARCHAR","evidence":"VARCHAR"}}
    for name,fields in optional_shapes.items():
        if name not in paths:db.execute("CREATE VIEW old_"+name+" AS SELECT "+",".join(f"CAST(NULL AS {t}) {ident(k)}" for k,t in fields.items())+" WHERE FALSE")
    cols={name:{r[0] for r in db.execute(f'DESCRIBE old_{name}').fetchall()} for name in set(paths)|set(optional_shapes)}
    def scoped(name):
        if "corpus" in cols[name]:return "corpus"
        if "study_id" in cols[name]:return "study_id"
        return None
    def native_reader(name):
        if "subj" in cols[name]:return "subj"
        if "participant_id" in cols[name]:return "participant_id"
        return None
    # Scoped original identifiers: stable in this input, never alternate output columns.
    cs=rows(db,"SELECT * FROM old_corpora")
    dsrows={str(x["corpus"]):x for x in cs}
    studyrows={str(x["corpus"]):x for x in rows(db,"SELECT * FROM old_study_designs")}
    if set(studyrows)!=set(dsrows):raise ValueError("Study/dataset inventory differs")
    if manifest.get("corpus_ids") is not None and set(manifest["corpus_ids"])!=set(dsrows):raise ValueError("Manifest corpus scope differs")
    public_rights={}
    if public:
        for rel in ("data/metadata/source_rights.csv","data/metadata/distribution_scope.json"):
            p=baseline/rel;receipt=manifest.get("files",{}).get(rel,{})
            if not p.is_file() or digest(p)!=receipt.get("sha256"):raise ValueError("Public projection requires pinned source-rights evidence: "+rel)
        scope=json.loads((baseline/"data/metadata/distribution_scope.json").read_text())
        rights=read_csv(baseline/"data/metadata/source_rights.csv")
        public_rights={r["corpus"]:r for r in rights}
        permitted={r["corpus"] for r in rights if str(r["included_public"]).casefold()=="true"}
        if scope.get("distribution")!="public" or set(scope["corpus_ids"])!=set(dsrows) or permitted!=set(dsrows):raise ValueError("Public distribution disagrees with source-rights scope")
    if public or set(dsrows)!=set(deposits):
        # Do not import metadata for private or partially retained experiment
        # groups. Preserve public component metadata even if a curated group
        # spans withheld components and cannot be safely reconstructed.
        def covered_experiment(r):
            components={c for c in re.split(r"[;,| ]+",r["corpora"]) if c}
            return bool(components) and components<=set(dsrows)
        experiment_register=[r for r in experiment_register if covered_experiment(r)]
        scoped_studies={r["study_id"] for r in experiment_register}
        study_register=[r for r in study_register if r["study_id"] in scoped_studies]
        study_id_map.clear()
        for r in experiment_register:
            for c in re.split(r"[;,| ]+",r["corpora"]):
                if c:study_id_map[c].add(r["study_id"])
    # A unique curated experiment can be attached to source-component rows.
    # Components spanning several experiment identifiers remain unallocated.
    component_experiments=defaultdict(set)
    for r in experiment_register:
        if r["experiment_id"]:
            for c in re.split(r"[;,| ]+",r["corpora"]):
                if c:component_experiments[c].add("hera-experiment:"+r["experiment_id"])
    def experiment_for(c):
        ids=component_experiments[c]
        return next(iter(ids)) if len(ids)==1 and not study(c).startswith("hera-scope:") else None
    inputs={}
    srid=key("hera-manifest",revision)
    common=defaultdict(list)
    common["sources"].append(dict(source_id=srid,source_type="archive_manifest",title=manifest.get("logical_release_id",revision),
        revision=revision,sha256=digest(Path(manifest_path)),access=source_access))
    srcmap={}
    canonical_study_ids=set()
    for r in study_register:
        sid="hera-study:"+r["study_id"]
        if sid in canonical_study_ids:raise ValueError("Duplicate curated study")
        canonical_study_ids.add(sid)
        common["studies"].append(dict(study_id=sid,title=r["study_label"],description=r.get("reported_total_scope") or None))
        ps=key("hera-census-study-source",r["study_id"],r["evidence_path"])
        common["sources"].append(dict(source_id=ps,source_type="curated_study_evidence",title=r["study_label"],local_ref=None if public else r["evidence_path"],access=source_access))
        common["study_sources"].append(dict(study_id=sid,source_id=ps,relation="IsDescribedBy",source_scope=r.get("evidence_locator") or None))
    exp_seen=set();sample_seen=set()
    for r in experiment_register:
        sid="hera-study:"+r["study_id"]
        if sid not in canonical_study_ids:raise ValueError("Experiment refers to missing curated study")
        eid="hera-experiment:"+r["experiment_id"] if r["experiment_id"] else None
        sample="hera-sample:"+r["sample_id"] if r["sample_id"] else None
        if eid and eid not in exp_seen:
            exp_seen.add(eid)
            common["experiments"].append(dict(experiment_id=eid,study_id=sid,experiment_label=r["unit_label"],description=r.get("evidence_summary") or None, design="mixed" if r["unit_label"]=="spacing" else None))
        if sample and sample not in sample_seen:
            sample_seen.add(sample)
            common["samples"].append(dict(sample_id=sample,study_id=sid,experiment_id=eid,sample_label=r["unit_label"],sample_role="source-defined group",unit_of_analysis=None,selection_rule=r.get("selector") or None))
    for c,x in dsrows.items():
        d=dataset(c);s=study(c);src=projected_source(c,revision); design=studyrows[c]
        upstream=deposits.get(c,{})
        common["datasets"].append(dict(dataset_id=d,name=d if c in SHARED_OPENNEURO else (value(x,"full_name") or c),description=None if c in SHARED_OPENNEURO else value(x,"short_description"),
            dataset_doi=(upstream.get("source_dataset_id","").removeprefix("dataverse:") if upstream.get("source_dataset_id","").startswith("dataverse:10.") else None),native_format=None if c in SHARED_OPENNEURO else "HERA native Parquet",native_format_version=None if c in SHARED_OPENNEURO else manifest.get("version")))
        if upstream.get("source_dataset_id"):
            usid=key("hera-upstream-source",c,upstream["source_dataset_id"])
            common["sources"].append(dict(source_id=usid,source_type=upstream["source_identity_scope"],dataset_id=d,title=upstream["source_dataset_id"],url=upstream.get("source_reference_original","").removeprefix("url:") if upstream.get("source_reference_original","").startswith("url:") else None,access=source_access))
            common["source_links"].append(dict(from_source_id=src,to_source_id=usid,relation="IsDerivedFrom"))
        common["sources"].append(dict(source_id=src,source_type="archive_dataset_snapshot",dataset_id=d,
            title="Frozen HERA projection: "+c,revision=revision,local_ref="data/parquet",licence=public_rights[c]["release_data_licence"] if public else value(x,"spdx_license"),access=source_access))
        common["source_links"].append(dict(from_source_id=src,to_source_id=srid,relation="IsPartOf"))
        common["dataset_versions"].append(dict(dataset_version_id=version(c,revision),dataset_id=d,version=revision,source_id=src))
        common["dataset_aliases"].append(dict(dataset_id=d,archive_name="HERA",source_namespace=c,source_id=src))
        if s not in canonical_study_ids:
            common["studies"].append(dict(study_id=s,title="Native unresolved study scope: "+(value(x,"full_name") or c),description="Native archive component with no unique row-to-study allocation; not an independent experiment",study_type="source_scope"))
            canonical_study_ids.add(s)
        common["study_sources"].append(dict(study_id=s,source_id=src,relation="IsDerivedFrom",source_scope="Frozen HERA native study component"))
        for actual in sorted(study_id_map.get(c,set())):
            sid="hera-study:"+actual
            if sid!=s:common["study_sources"].append(dict(study_id=sid,source_id=src,relation="IsDerivedFrom",source_scope="Contains source evidence; individual row allocation unresolved"))
        paper_doi=value(design,"paper_doi");paper_title=value(design,"paper_title")
        if paper_doi or paper_title:
            pid=key("hera-pub",paper_doi or paper_title);ps=key("hera-paper",pid)
            if not any(r["publication_id"]==pid for r in common["publications"]):
                common["publications"].append(dict(publication_id=pid,title=paper_title,doi=paper_doi,citation=value(x,"apa_citation"),url=value(design,"paper_url")))
                common["sources"].append(dict(source_id=ps,source_type="publication_reference",publication_id=pid,title=paper_title,
                    url=value(design,"paper_url"),access=source_access))
            common["study_sources"].append(dict(study_id=s,source_id=ps,relation="IsDescribedBy",source_scope="HERA study metadata"))
        task=value(design,"reading_task")
        if task:common["tasks"].append(dict(task_id=key("hera-task",c),study_id=s,task_name=str(task),task_description=value(design,"naturalness"),protocol_summary="; ".join(f"{k}: {design[k]}" for k in ("text_unit","comprehension_check","script","reading_direction") if design.get(k) is not None) or None))
        pop=value(design,"population")
        if pop:common["populations"].append(dict(population_id=key("hera-pop",c),study_id=s,description=str(pop)))
        # Reusable exact study/corpus metadata beyond shared fields stay as provenance, not another canonical catalogue.
        inputs[c]={"corpus_metadata":x,"study_metadata":design,"source_dataset_census":None if public else deposits.get(c),"identity_census":None if public else census.get(c)}
    add_citations(common, dsrows, {c:projected_source(c,revision) for c in dsrows},
                  {c:study(c) for c in dsrows}, source_access)
    # Source keys are named in the original data; if registry details are missing
    # explicitly retain the old source identifier as an unresolved source reference.
    for n in ("reading_events","fixation_events","trial_designs","outcomes"):
        if n not in paths or "source_id" not in cols[n]:continue
        c=scoped(n)
        for row in rows(db,f"SELECT DISTINCT {c} AS c, source_id AS k FROM old_{n} WHERE {c} IS NOT NULL AND source_id IS NOT NULL"):
            cc,k=str(row["c"]),str(row["k"])
            if (cc,k) in srcmap:continue
            if cc not in dsrows:raise ValueError("Uncatalogued source dataset "+cc)
            sid=native_source(cc,k,revision);srcmap[(cc,k)]=sid;v=registry.get(cc+"::"+k,registry.get(k,{}))
            common["sources"].append(dict(source_id=sid,source_type="source_file" if v else "source_reference",
                dataset_id=dataset(cc),title=value(v,"source_name"),url=value(v,"url"),sha256=value(v,"sha256"),
                local_ref=value(v,"path") or k,licence=value(v,"licence"),access=source_access))
            common["source_links"].append(dict(from_source_id=projected_source(cc,revision),to_source_id=sid,relation="IsDerivedFrom"))
    # Source rights and provenance remain confined to this private bundle.
    # Cognate source_id is a dictionary entry/sense identifier, not a source
    # document identifier. Register its actual dictionary resource provenance.
    if "cognate_similarity_l1_en" in paths:
        lexical=[]
        for row in rows(db,"SELECT DISTINCT source,source_url,licence FROM old_cognate_similarity_l1_en"):
            label,ref,licence=row["source"],row["source_url"],row["licence"]
            sid=key("hera-lexical-resource",label,ref,licence)
            is_url=isinstance(ref,str) and ref.startswith(("https://","http://"))
            common["sources"].append(dict(source_id=sid,source_type="lexical_resource",title=label,url=ref if is_url else None,local_ref=None if is_url else ref,licence=licence,access=source_access))
            common["source_links"].append(dict(from_source_id=srid,to_source_id=sid,relation="IsDerivedFrom"))
            lexical.append((label,ref,licence,sid))
        db.register("lexical_source_lookup",pa.table({k:pa.array([x[i] for x in lexical],type=pa.string()) for i,k in enumerate(("source","source_url","licence","source_id"))}))
    # Record IDs are not independently identified people, notably all TOA recordings.
    participants=rows(db,"SELECT * FROM old_participants")
    record_rows={(str(x["corpus"]),str(x["subj"])):x for x in participants if x.get("subj") is not None}
    # Include source records appearing only in outcomes, assignments or fixations.
    for n in ("reading_events","fixation_events","trial_designs","outcomes","assessments","reader_profiles","encounter_histories","token_spatial_pupil"):
        if n not in paths:continue
        c,r=scoped(n),native_reader(n)
        if not c or not r:continue
        for o in rows(db,f"SELECT DISTINCT {c} AS c, cast({r} AS VARCHAR) AS k FROM old_{n} WHERE {c} IS NOT NULL AND {r} IS NOT NULL"):
            record_rows.setdefault((str(o["c"]),str(o["k"])),{})
    rm=[];by_record={}
    for (c,k),x in record_rows.items():
        if c not in dsrows:raise ValueError("Uncatalogued reader namespace "+c)
        rid=participant_record(c,k,revision)
        # Identify only documented participant-grain source keys; records in other
        # source components remain unknown rather than inflating person counts.
        pid=membership(k) if c in person_grain and x else None
        common["participant_records"].append(dict(participant_record_id=rid,dataset_id=dataset(c),participant_id=pid))
        attrs={"native_source_reader_key":k}
        # Full reading-specific metadata lives in reading_participant_details.
        common["participant_record_keys"].append(dict(participant_record_key_id=key("hera-record-key",c,k,revision),
            participant_record_id=rid,dataset_version_id=version(c,revision),source_namespace="HERA native reader key",source_record=k,
            source_person=k if c in person_grain or c in UNRESOLVED_NEURAL else None,source_id=projected_source(c,revision),attrs_json=js(attrs)))
        if pid:
            common["participants"].append(dict(dataset_id=dataset(c),participant_id=pid,age=numeric(x.get("age")),sex=sex(x.get("sex"))))
        rm.append((c,k,rid,pid));by_record[(c,k)]=rid
    # A separate immutable evidence document retains full original identity link fields.
    # Canonical endpoint scope contains language only; evidence is not merged into identity.
    for o in (rows(db,"SELECT * FROM old_person_links") if "person_links" in paths else []):
        ca,cb=str(o["corpus_a"]),str(o["corpus_b"]);ka,kb=str(o["subj_a"]),str(o["subj_b"])
        a=by_record[(ca,ka)];b=by_record[(cb,kb)]
        row=dict(from_record_id=a,from_scope=js({"text_lang":o.get("text_lang_a")}),
            to_record_id=b,to_scope=js({"text_lang":o.get("text_lang_b")}),relation=o["relation"])
        common["person_links"].append(row)
        did=key("hera-person-link-evidence",a,b,row["from_scope"],row["to_scope"],row["relation"])
        common["evidence_documents"].append(dict(evidence_document_id=did,source_id=srid,hed_schema_version=hard_data.HED_REVISION,payload=js({"native_person_link":o})))
        common["evidence_sources"].append(dict(evidence_document_id=did,local_source_id="native",source_id=srid))
        common["assertions"].append(dict(assertion_id=key("hera-link-assertion",did),entity_table="person_links",entity_key=js(row),
            evidence_document_id=did,hed_evidence=js([{"source":"native","where":"person_links original qualified row","quote":str(o.get("evidence") or "")}]),
            basis="stated",original_value=js(o),status="accepted"))
    # Preserve original facts and complete source metadata, without pretending
    # every source description is a completed HED task model.
    metadata_path=output.parent/(output.name+".native-input-metadata.json")
    if metadata_path.exists():raise FileExistsError(metadata_path)
    # SQL lookup relations are temporary, never output as alternative aliases.
    dmap=pa.table({"c":list(dsrows),"dataset_id":[dataset(c) for c in dsrows],"study_id":[study(c) for c in dsrows],
        "experiment_id":pa.array([experiment_for(c) for c in dsrows],type=pa.string()),"dataset_version_id":[version(c,revision) for c in dsrows],"snapshot_source_id":[projected_source(c,revision) for c in dsrows]})
    db.register("dataset_lookup",dmap)
    db.register("record_lookup",pa.table({k:pa.array([x[i] for x in rm],type=pa.string()) for i,k in enumerate(("c","k","participant_record_id","participant_id"))}))
    sm=list(srcmap.items())
    db.register("source_lookup",pa.table({"c":pa.array([x[0][0] for x in sm],type=pa.string()),"k":pa.array([x[0][1] for x in sm],type=pa.string()),"source_id":pa.array([x[1] for x in sm],type=pa.string())}))
    # Domain ids generated in SQL to avoid loading large tables in Python.
    # The JSON list serialization makes all scoped source keys unambiguous.
    def sid_expr(prefix, *parts): return quote(prefix+":")+" || substr(sha256(cast(to_json(list_value("+",".join(parts)+")) AS VARCHAR)),1,32)"
    def scol(n,col,default="NULL"):return f"t.{ident(col)}" if col in cols[n] else default
    def scope_sql(n):return scol(n,scoped(n))
    def reader_sql(n):return f"cast({scol(n,native_reader(n))} AS VARCHAR)" if native_reader(n) else "NULL"
    def context_sql(n):
        c=scope_sql(n);r=reader_sql(n)
        return f"old_{n} t JOIN dataset_lookup d ON {c}=d.c LEFT JOIN record_lookup p ON p.c=d.c AND p.k={r} LEFT JOIN source_lookup s ON s.c=d.c AND s.k={scol(n,'source_id')}"
    # Verify source design keys before creating observation contexts.
    db.execute("""CREATE TEMP TABLE design_map AS
        SELECT d.c, t.design_id AS native_design_key, d.dataset_id,d.dataset_version_id,d.study_id,d.experiment_id,p.participant_record_id,p.participant_id,
        coalesce(s.source_id,d.snapshot_source_id) source_id,
        """+sid_expr("hera-trial","d.c","cast(t.design_id AS VARCHAR)")+""" observation_unit_id,
        """+scol("trial_designs","trial_id")+""" AS native_trial_key,
        """+scol("trial_designs","condition")+""" AS raw_condition,
        """+scol("trial_designs","assignment_status")+""" AS assignment_status
        FROM """+context_sql("trial_designs"))
    if db.execute("SELECT 1 FROM design_map GROUP BY c,native_design_key HAVING count(*)>1 LIMIT 1").fetchone():raise ValueError("Duplicate source design identity")
    db.execute("""CREATE TEMP TABLE outcomes_map AS
        SELECT d.c,d.dataset_id,d.dataset_version_id,d.study_id,d.experiment_id,p.participant_record_id,p.participant_id,
        coalesce(s.source_id,d.snapshot_source_id) source_id,t.outcome_id AS native_outcome_key,
        """+sid_expr("hera-outcome","d.c","cast(t.outcome_id AS VARCHAR)")+""" outcome_id,
        """+sid_expr("hera-outcome-context","d.c","cast(t.outcome_id AS VARCHAR)")+""" observation_unit_id,
        """+sid_expr("hera-measure","d.c","coalesce(cast(t.outcome_name AS VARCHAR),'unknown')","coalesce(cast(t.outcome_unit AS VARCHAR),'')")+""" measurement_id,
        cast(t.outcome_name AS VARCHAR) outcome_name,cast(t.outcome_unit AS VARCHAR) outcome_unit,
        t.value AS value,t.linkage_status,
        """+scol("outcomes","response_text")+""" AS response_text
        FROM """+context_sql("outcomes"))
    if db.execute("SELECT 1 FROM outcomes_map GROUP BY c,native_outcome_key HAVING count(*)>1 LIMIT 1").fetchone():raise ValueError("Duplicate source outcome identity")
    db.execute("CREATE TEMP TABLE condition_map AS SELECT DISTINCT c,study_id,experiment_id,dataset_id,raw_condition, "+sid_expr("hera-condition","c","cast(raw_condition AS VARCHAR)")+" condition_id FROM design_map WHERE raw_condition IS NOT NULL AND trim(cast(raw_condition AS VARCHAR))<>''")
    db.execute("CREATE TEMP TABLE assignment_map AS SELECT t.*, c.condition_id, "+sid_expr("hera-assignment","t.c","cast(native_design_key AS VARCHAR)")+" assignment_id FROM design_map t JOIN condition_map c ON c.c=t.c AND c.raw_condition=t.raw_condition")
    # All common SQL projections are cast directly against HaRD's executable
    # physical schema, not a copied schema.
    def sqltable(name,select):
        schema=hard_data.SCHEMAS[name]
        res=db.execute(select)
        q=res.to_arrow_table() if hasattr(res,"to_arrow_table") else res.fetch_arrow_table()
        q=q.select(schema.names) if set(schema.names)<=set(q.column_names) else q
        if q.column_names!=schema.names:raise ValueError((name,q.column_names,schema.names))
        return hard_data.align_table(name,q,allow_cast=True)
    def complete_sql(name,expressions,source):
        schema=hard_data.SCHEMAS[name]
        return sqltable(name,"SELECT "+",".join(f"{expressions.get(c,'NULL')} AS {ident(c)}" for c in schema.names)+" "+source)
    tables={}
    # Native design and outcome events are contexts, not invented timestamps.
    unit_fields={k:k for k in ("observation_unit_id","dataset_version_id","dataset_id","participant_record_id","participant_id","source_id","experiment_id")}
    def obs_project(kind,source,native):
        fields={**unit_fields,"unit_kind":quote(kind),"native_record_key":f"to_json(struct_pack(source_key:={native}))"}
        return complete_sql("observation_units",fields,"FROM "+source)
    tables["observation_units"]=pa.concat_tables([obs_project("trial","design_map","native_design_key"),obs_project("outcome_record","outcomes_map","native_outcome_key")])
    tables["conditions"]=complete_sql("conditions",{"condition_id":"condition_id","study_id":"study_id","experiment_id":"experiment_id","condition_label":"cast(raw_condition AS VARCHAR)","dataset_id":"dataset_id","source_condition":"cast(raw_condition AS VARCHAR)"},"FROM condition_map")
    tables["assignments"]=complete_sql("assignments",{"assignment_id":"assignment_id","condition_id":"condition_id","observation_unit_id":"observation_unit_id",
        "participant_record_id":"participant_record_id","assignment_unit":quote("trial"),"assignment_status":"coalesce(cast(assignment_status AS VARCHAR),'observed')",
        "source_id":"source_id","native_key":"cast(native_design_key AS VARCHAR)"},"FROM assignment_map")
    tables["measurements"]=complete_sql("measurements",{"measurement_id":"measurement_id","measurement_kind":quote("analysis_definition"),
        "study_id":"study_id","experiment_id":"experiment_id","name":"coalesce(outcome_name,'unknown source measure')","unit":"outcome_unit"},"FROM (SELECT DISTINCT measurement_id,study_id,experiment_id,outcome_name,outcome_unit FROM outcomes_map)")
    tables["measurement_sources"]=complete_sql("measurement_sources",{"mapping_id":sid_expr("hera-measure-source","measurement_id","source_id"),
        "measurement_id":"measurement_id","source_id":"source_id","native_table":quote("outcomes"),"native_field":quote("value"),
        "mapping_rule":quote("Source-scale value retained; no standardisation")},"FROM (SELECT DISTINCT measurement_id,source_id FROM outcomes_map)")
    tables["outcomes"]=complete_sql("outcomes",{"outcome_id":"outcome_id","measurement_id":"measurement_id","observation_unit_id":"observation_unit_id",
        "value":"case when isfinite(cast(value AS DOUBLE)) then cast(value AS DOUBLE) end",
        "source_id":"source_id","native_record_key":"to_json(struct_pack(source_key:=native_outcome_key))",
        "value_status":"case when value is null then 'unavailable' when isfinite(cast(value AS DOUBLE)) then 'observed' else 'nonfinite_source_value' end"},"FROM outcomes_map")
    db.execute("""CREATE TEMP TABLE links_map AS SELECT o.outcome_id, d.observation_unit_id,a.assignment_id,
           cast(l.relation AS VARCHAR) relation,o.source_id,
           l.source_ordinal, l.evidence
           FROM (SELECT *,row_number() OVER () AS source_ordinal FROM old_outcome_links) l JOIN outcomes_map o ON o.c=l.study_id AND o.native_outcome_key=l.outcome_id
           JOIN design_map d ON d.c=l.study_id AND d.native_design_key=l.design_id
           LEFT JOIN assignment_map a ON a.observation_unit_id=d.observation_unit_id""")
    check_equal(db.execute("SELECT count(*) FROM old_outcome_links").fetchone()[0],db.execute("SELECT count(*) FROM links_map").fetchone()[0],"Outcome link count")
    db.execute("CREATE TEMP TABLE links_canonical AS SELECT *, "+sid_expr("hera-link","outcome_id","observation_unit_id","relation","cast(source_ordinal AS VARCHAR)")+" AS outcome_link_id FROM links_map")
    tables["outcome_links"]=complete_sql("outcome_links",{"outcome_link_id":"outcome_link_id",
        "outcome_id":"outcome_id","observation_unit_id":"observation_unit_id","assignment_id":"assignment_id","relation":"relation","source_id":"source_id","native_key":"cast(source_ordinal AS VARCHAR)"},"FROM links_canonical")
    provenance_summary=add_provenance(common,db,paths,cols,dsrows,srcmap,revision,srid,source_access,public,REPO_ROOT,dataset,projected_source)
    # Derived spacing results are deliberately limited to authorised private builds.
    result_rows = add_spacing_results(db, tables, common, revision) if not public and "spacing" in dsrows and {"phase","condition","item_id"} <= cols["outcomes"] else None
    source_registry_exact=hard_data.SourceRegistry()
    for row in common["sources"]:source_registry_exact.add(row)
    common["sources"]=source_registry_exact.rows
    for name,records in common.items():
        pk=hard_data.CONTRACT[name]["pk"]
        seen={}
        for r in records:
            k=tuple(r.get(f) for f in pk)
            if k in seen and seen[k]!=r:raise ValueError(f"Conflicting shared {name} row for {k}")
            seen[k]=r
        tables[name]=hard_data.table(name,list(seen.values()))
    if result_rows:
        for name, records in result_rows.items():
            added = hard_data.table(name, records)
            tables[name] = pa.concat_tables([tables[name], added]) if name in tables else added
    # Metadata not collected/preserved by this input is unavailable, not absent.
    coverage={name:("present" if name in tables and len(tables[name]) else "unavailable")
              for name in hard_data.TABLES if name not in {"releases","release_coverage"}}
    if public and "person_links" not in paths:coverage["person_links"]="withheld"
    if public:
        for name in ("contrasts", "contrast_terms", "results", "result_statistics", "condition_moments", "condition_covariances", "result_links", "result_covariances"):
            coverage[name] = "withheld"
    tables=hard_data.release_tables(tables,release_id=key("hera-hard",revision),archive_name="HERA",version=manifest.get("version") or "0.1.0-private",
        distribution=release_distribution,manifest_source_id=srid,coverage=coverage,revision=revision)
    hard_data.write_release(output,tables)
    domain=output/"domain";domain.mkdir()
    def copy(query,name):
        dest=domain/(name+".parquet")
        db.execute(f"COPY ({query}) TO {quote(dest)} (FORMAT PARQUET, COMPRESSION ZSTD)")
        return dest
    # Domain storage: common foreign keys introduced exactly once, native labels
    # retained only in explicitly named provenance/detail fields where needed.
    for n in sorted(set(paths)-COMMON_INPUT):
        c=scoped(n);r=native_reader(n)
        exclude=set();add=[];join=""
        if c:
            join=f" JOIN dataset_lookup d ON {c}=d.c" if "corpus" not in cols[n] else " JOIN dataset_lookup d ON t.corpus=d.c"
            exclude|={"corpus","study_id"}&cols[n]
            add += ["d.dataset_id AS dataset_id","d.dataset_version_id AS dataset_version_id"]
            if "study_id" in cols[n]:add += ["d.study_id AS study_id"]
            if r:
                join+=f" LEFT JOIN record_lookup p ON p.c=d.c AND p.k=cast(t.{ident(r)} AS VARCHAR)"
                exclude|={"subj","participant_id"}&cols[n]
                add+=["p.participant_record_id AS participant_record_id"]
                if {"subj","participant_id"}<=cols[n]:
                    add+=["case when cast(t.participant_id AS VARCHAR)<>cast(t.subj AS VARCHAR) then t.participant_id end AS native_participant_key"]
            if "source_id" in cols[n]:
                join+=" LEFT JOIN source_lookup s ON s.c=d.c AND s.k=t.source_id"
                exclude.add("source_id");add+=["coalesce(s.source_id,d.snapshot_source_id) AS source_id"]
            if "design_id" in cols[n]:
                join+=" LEFT JOIN design_map dm ON dm.c=d.c AND dm.native_design_key=t.design_id"
                exclude.add("design_id");add+=["dm.observation_unit_id AS observation_unit_id","case when dm.observation_unit_id is null then t.design_id end AS unresolved_native_design_key"]
            if "session_id" in cols[n]:
                exclude.add("session_id");add+=["t.session_id AS native_session_key"]
            if "condition" in cols[n]:
                exclude.add("condition");add+=["t.condition AS native_condition"]
        if n in ("reading_events","token_spatial_pupil","fixation_events") and "event_id" in cols[n]:
            # Native HERA integer word-occurrence identity, distinct from the HaRD
            # canonical timed-event key. Fixation rows hold a nullable occurrence FK.
            exclude.add("event_id");add+=["t.event_id AS reading_event_id"]
        if n=="word_lexicon_en":
            # External lexical properties and archive-derived word-reading
            # estimates have different scientific lineage. Retain the word key
            # and each original estimate, with no alternative-analysis columns
            # in the lexical resource relation.
            eye_fields=sorted(f for f in cols[n] if f.startswith("eye_"))
            if eye_fields:
                fields=",".join(ident(f) for f in eye_fields)
                eligible=" OR ".join(ident(f)+" IS NOT NULL" for f in eye_fields)
                if db.execute("SELECT count(*)<>count(DISTINCT word_key) FROM old_word_lexicon_en").fetchall()[0][0]:raise ValueError("English lexicon word_key is not unique")
                copy("SELECT word_key,"+fields+" FROM old_word_lexicon_en WHERE "+eligible,"word_reading_estimates_en")
                exclude.update(eye_fields)
        if n=="cognate_similarity_l1_en":
            join+=" JOIN lexical_source_lookup ls ON t.source IS NOT DISTINCT FROM ls.source AND t.source_url IS NOT DISTINCT FROM ls.source_url AND t.licence IS NOT DISTINCT FROM ls.licence"
            exclude|={"source_id","source","source_url","licence"}
            add+=["t.source_id AS lexicon_record_id","ls.source_id AS source_id"]
        # Text relations use scoped endpoint names.
        for old,new in (("left_corpus","left_dataset_id"),("right_corpus","right_dataset_id"),("corpus_a","dataset_id_a"),("corpus_b","dataset_id_b")):
            if old in cols[n]:
                exclude.add(old);add.append(f"case when t.{old}='reading_brain_l1' then 'ds003974' when t.{old}='reading_brain_l2' then 'ds003872' when t.{old} is not null then 'hera:'||cast(t.{old} AS VARCHAR) end AS {new}")
        sel="t.*"+(" EXCLUDE ("+",".join(ident(x) for x in sorted(exclude))+")" if exclude else "")
        if add:sel+=", "+", ".join(add)
        # Qualify table alias for scope fields.
        if c and "corpus" not in cols[n]:join=join.replace(f" ON {c}=d.c",f" ON t.{c}=d.c",1)
        dest=copy(f"SELECT {sel} FROM old_{n} t{join}",n)
        check_equal(pq.read_metadata(paths[n]).num_rows,pq.read_metadata(dest).num_rows,"Native "+n+" row preservation")
    # Native trial fields and source outcome/exposure contextual payload, with
    # unique outcomes stored ONLY in the shared table.
    # New source stages may omit optional native fields. Keep every source
    # detail that is present, and do not assume a historical release's columns.
    def exclude_native(name,fields):
        have=sorted(set(fields)&cols[name])
        return "t.*"+(" EXCLUDE ("+",".join(ident(k) for k in have)+")" if have else "")
    trial_detail=exclude_native("trial_designs",("corpus","subj","study_id","participant_id","design_id","source_id","condition","assignment_status","session_id"))
    copy("SELECT m.observation_unit_id, "+trial_detail+", "+scol("trial_designs","session_id")+" AS native_session_key, "+scol("trial_designs","condition")+" AS native_condition, "+scol("trial_designs","assignment_status")+" AS native_assignment_status FROM old_trial_designs t JOIN design_map m ON m.c=t.study_id AND m.native_design_key=t.design_id","reading_trial_details")
    outcome_detail=exclude_native("outcomes",("corpus","subj","study_id","participant_id","outcome_id","source_id","outcome_name","outcome_unit","value","linkage_status","design_id","session_id"))
    copy("SELECT m.outcome_id, "+outcome_detail+", "+scol("outcomes","design_id")+" AS native_design_key, "+scol("outcomes","session_id")+" AS native_session_key, "+scol("outcomes","linkage_status")+" AS native_linkage_status, case when not isfinite(cast(t.value AS DOUBLE)) then t.value end AS native_nonfinite_value FROM old_outcomes t JOIN outcomes_map m ON m.c=t.study_id AND m.native_outcome_key=t.outcome_id","outcome_details")
    copy("SELECT outcome_link_id,evidence FROM links_canonical","outcome_link_details")
    person_detail=exclude_native("participants",("corpus","subj","age","sex"))
    copy("SELECT p.participant_record_id,"+person_detail+", "+scol("participants","age")+" AS native_age, "+scol("participants","sex")+" AS native_sex FROM old_participants t JOIN record_lookup p ON p.c=t.corpus AND p.k=t.subj","reading_participant_details")
    # Metadata source artifacts remain separately identifiable (not query aliases).
    metadata_path.write_text(json.dumps(inputs,indent=2,default=str)+"\n")
    shutil.move(metadata_path,output/"native-input-metadata.json")
    for name,query in (("reading_trial_details","SELECT count(*) FROM old_trial_designs"),("outcome_details","SELECT count(*) FROM old_outcomes")):
        check_equal(db.execute(query).fetchone()[0],pq.read_metadata(domain/(name+".parquet")).num_rows,name)
    preserved_metadata={};missing_source_metadata=[]
    metadata_names=[rel for rel in sorted(manifest["files"]) if rel in {
        "data/metadata/source_rights.csv","data/metadata/distribution_scope.json",
        "data/metadata/reference_feature_scope.json"} or rel.startswith("data/metadata/reference-resources/")]
    for rel in metadata_names:
        p=(baseline/rel).resolve()
        if not p.is_relative_to(baseline/"data/metadata"):raise ValueError("Invalid source metadata path: "+rel)
        if not p.is_file():
            missing_source_metadata.append(rel)
            continue
        receipt=manifest["files"][rel]
        if digest(p)!=receipt["sha256"]:raise ValueError("Source rights metadata checksum differs: "+rel)
        dest=output/"provenance"/Path(rel).relative_to("data/metadata");dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,dest)
        if digest(dest)!=receipt["sha256"]:raise ValueError("Source rights metadata changed while copying: "+rel)
        preserved_metadata[rel]={"path":str(dest.relative_to(output)),"sha256":receipt["sha256"]}
    native_metadata={
        "hard_data_source_revision":HARD_DATA_SOURCE_REVISION,"hard_data_package_version":hard_data.__version__,
        "preserved_metadata":preserved_metadata,"missing_source_metadata":missing_source_metadata,"field_provenance_summary":provenance_summary,
        "input_metadata":{"path":"native-input-metadata.json","sha256":digest(output/"native-input-metadata.json")}}
    native_metadata["source_receipts"]=standard_source_receipts(native_metadata)
    hard_data.write_native_manifest(output,{p.stem:p.relative_to(output) for p in sorted(domain.glob("*.parquet"))},metadata=native_metadata)
    db.close()
    # The current pointer is installed only if the exact source stage is still
    # the one whose files were read for this canonical build.
    verify_native_inputs()
    if final_output.exists():raise FileExistsError(final_output)
    output.rename(final_output)
    return final_output

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,required=True);p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--source-registry",type=Path)
    a=p.parse_args();print(build(a.baseline,a.manifest,a.output,a.source_registry))
if __name__=="__main__": main()
