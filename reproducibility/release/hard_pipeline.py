"""Local canonical HaRD builds from HERA's native ingestion and rights stages.

The source-adapter stage is not an installed archive. The final output contains
only HaRD common tables and registered native domain relations. The two release
channels run through one canonical builder; the public rights projection is
performed before canonical assembly and is never a separate schema.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path
import duckdb
import hard_data

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from build_hera_hard import build, digest, HARD_DATA_SOURCE_REVISION

def json_write(path,value):
    path.write_text(json.dumps(value,indent=2,sort_keys=True,default=str)+"\n")

def stage_manifest(root, *, version="working", distribution="full", source_code_revision=None,source_registry_sha256=None):
    """Inventory an immutable native stage before handing it to the builder."""
    root=Path(root).resolve()
    table_root=root/"data/parquet"
    if not table_root.is_dir():raise ValueError(f"No native adapter stage: {table_root}")
    paths=sorted(table_root.glob("*.parquet"))
    if not paths:raise ValueError("Empty native adapter stage")
    meta=[root/p for p in ("data/metadata/source_rights.csv","data/metadata/distribution_scope.json","data/metadata/reference_feature_scope.json")]
    meta+=sorted(x for x in (root/"data/metadata/reference-resources").rglob("*") if x.is_file())
    paths+= [p for p in meta if p.is_file()]
    assets=[hard_data.file_receipt(p,relative_to=root) for p in paths]
    files={r["path"]:{k:v for k,v in r.items() if k!="path"} for r in assets}
    con=duckdb.connect()
    try:corpora=[r[0] for r in con.read_parquet(str(table_root/"corpora.parquet")).project("corpus").order("corpus").fetchall()]
    finally:con.close()
    identity={"files":files,"corpus_ids":corpora,"distribution":distribution,"version":version,"source_code_revision":source_code_revision,"source_registry_sha256":source_registry_sha256,"hard_data_package_version":hard_data.__version__,"hard_data_source_revision":HARD_DATA_SOURCE_REVISION,"hard_data_schema_fingerprint":hard_data.SCHEMA_FINGERPRINT}
    checksum=hashlib.sha256(hard_data.canonical_json(identity).encode()).hexdigest()
    return {"revision":"native-stage:"+checksum,"manifest":{**identity,"logical_release_id":version+"-"+checksum[:16]}}

def stage_registry(root, existing=None):
    """Merge source-file receipts produced by current source adapter staging.

    Row-level source keys from an adapter may differ from actual filenames;
    map only exact filename/stem keys. Unknown keys remain source references
    in the canonical builder. Never infer identity from an ambiguous suffix.
    """
    registry=dict(json.loads(Path(existing).read_text())) if existing and Path(existing).exists() else {}
    receipts=Path(root)/"data/derived/native-source-receipts"
    for receipt in sorted(receipts.glob("*.json")):
        corpus=receipt.stem
        payload=json.loads(receipt.read_text())
        for p,d in payload.get("source_sha256",{}).items():
            # Standard HERA adapters use the source file basename or its stem.
            # Conflicting keys across stages are omitted rather than overwritten.
            name=Path(p).name
            row={"source_name":name,"path":p,"sha256":d}
            for native_key in (name,Path(name).stem):
                k=corpus+"::"+native_key
                old=registry.get(k)
                if old is None:registry[k]=row
                elif old.get("sha256")!=d:registry[k]={"source_name":k,"path":k}
    return registry

def code_revision(root):
    try:return subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True,stderr=subprocess.DEVNULL).strip()
    except subprocess.CalledProcessError:return None

def registry_digest(registry):return hashlib.sha256(hard_data.canonical_json(registry).encode()).hexdigest()

def build_local(root, output, *, version="working", source_registry=None, expected_revision=None):
    """Build a fresh complete local archive after native adapter promotion."""
    root=Path(root).resolve();output=Path(output).resolve()
    source_registry=source_registry or root/"reports/tables/sl1064/source_files.json"
    resources=stage_registry(root,source_registry)
    manifest=stage_manifest(root,version=version,source_code_revision=code_revision(root),source_registry_sha256=registry_digest(resources))
    if expected_revision is not None and expected_revision!=manifest["revision"]:raise RuntimeError("Native source stage changed before assembly")
    # Sidecar source-stage receipts live only in temporary build storage.
    with tempfile.TemporaryDirectory(prefix="hera-hard-input-") as td:
        mp=Path(td)/"source-manifest.json";json_write(mp,manifest)
        reg=Path(td)/"sources.json";json_write(reg,resources)
        return build(root,mp,output,reg)

def build_current(root, *, source_registry=None):
    """Install the latest complete canonical HaRD build with an atomic pointer.

    Each bundle is immutable, so a failed build does not replace the last
    verified archive. The pointer is only to a canonical HaRD directory.
    """
    root=Path(root).resolve()
    work=root/"data/hard";work.mkdir(parents=True,exist_ok=True)
    source_registry=source_registry or root/"reports/tables/sl1064/source_files.json"
    manifest=stage_manifest(root,source_code_revision=code_revision(root),source_registry_sha256=registry_digest(stage_registry(root,source_registry)))
    checksum=manifest["revision"].split(":")[-1]
    bundle=work/"builds"/checksum
    if not bundle.exists():
        bundle.parent.mkdir(parents=True,exist_ok=True)
        build_local(root,bundle,source_registry=source_registry,expected_revision=manifest["revision"])
    else:
        # Validate immutable existing output rather than overwriting.
        common=hard_data.read_release(bundle);hard_data.read_native_manifest(bundle)
        if common["releases"].to_pylist()[0]["revision"]!=manifest["revision"]:raise ValueError("Existing bundle source revision differs")
    pointer=work/"current.json"
    temporary=work/".current.json.tmp"
    json_write(temporary,{"bundle":str(bundle.relative_to(work)),"source_revision":manifest["revision"],"hard_data_schema_fingerprint":hard_data.SCHEMA_FINGERPRINT})
    os.replace(temporary,pointer)
    return bundle

def prepare_pair(root, candidate, *, version, github_revision):
    """Rights-select actual native data, then build one HaRD contract per scope.

    Native release projections are temporary input artifacts: no second native
    release is left in the candidate. This function only prepares local files.
    """
    from reproducibility.release.distributions import build_distributions
    root=Path(root).resolve();candidate=Path(candidate).resolve()
    if candidate.exists():raise FileExistsError(candidate)
    if candidate==root or candidate.is_relative_to(root/"data/parquet"):
        raise ValueError("Use a separate HaRD candidate workspace")
    candidate.parent.mkdir(parents=True,exist_ok=True)
    temporary=candidate.with_name(candidate.name+".building")
    if temporary.exists():raise FileExistsError(temporary)
    temporary.mkdir()
    try:
        with tempfile.TemporaryDirectory(prefix="hera-native-rights-",dir=candidate.parent) as t:
            stage=Path(t)/"projected"
            # Existing rights selection derives its native audit views in a
            # temporary catalogue, never an installed parallel archive.
            native_db=Path(t)/"native-stage.duckdb"
            subprocess.run([sys.executable,str(root/"scripts/build_hera_duckdb.py"),"--parquet-dir",str(root/"data/parquet"),"--output",str(native_db)],cwd=root,check=True)
            result=build_distributions(root,stage,version=version,github_revision=github_revision,source_db=native_db)
            for channel in ("full","public"):
                source=stage/channel
                # Projection already validated all native source rows, licenses
                # and output checksums. Exact identity is independently pinned.
                reg=None;reg_sha=None
                if channel=="full":
                    reg=Path(t)/"full-sources.json"
                    resources=stage_registry(root,root/"reports/tables/sl1064/source_files.json")
                    json_write(reg,resources);reg_sha=registry_digest(resources)
                manifest=stage_manifest(source,version=version,distribution=channel,source_code_revision=github_revision,source_registry_sha256=reg_sha)
                mp=Path(t)/f"{channel}-input.json";json_write(mp,manifest)
                answer=build(source,mp,temporary/channel,reg)
                from validate_hera_hard import compare
                metrics=compare(source,answer,manifest["revision"],github_revision)
                json_write(temporary/f"{channel}-scientific-acceptance.json",metrics)
                if metrics["failures"]:raise ValueError(f"{channel} scientific parity failed: {len(metrics['failures'])} metrics")
            # Keep the projection's verification report, not a parallel dataset.
            json_write(temporary/"source-projection-validation.json",json.loads((stage/"validation.json").read_text()))
        report_names=["source-projection-validation.json","full-scientific-acceptance.json","public-scientific-acceptance.json"]
        json_write(temporary/"candidate.json",{"format":"HaRD","version":version,"github_revision":github_revision,"report_sha256":{name:digest(temporary/name) for name in report_names},
            "schema_fingerprint":hard_data.SCHEMA_FINGERPRINT,"distributions":["full","public"],"published":False})
        verify_pair(temporary)
        temporary.rename(candidate)
    except BaseException:
        # Leave explicit .building output for diagnosis; never mark it current.
        raise
    return {"candidate":str(candidate),"format":"HaRD","version":version,"published":False}

def verify_pair(candidate):
    candidate=Path(candidate)
    reports={};ids={}
    receipt=json.loads((candidate/"candidate.json").read_text())
    for name,sha in receipt["report_sha256"].items():
        if digest(candidate/name)!=sha:raise ValueError("Candidate scientific report changed: "+name)
    for channel in ("full","public"):
        if json.loads((candidate/f"{channel}-scientific-acceptance.json").read_text())["failures"]:raise ValueError("Candidate scientific parity failed: "+channel)
    for channel in ("full","public"):
        path=candidate/channel
        common=hard_data.read_release(path)
        native=hard_data.read_native_manifest(path)
        if native["metadata"].get("missing_source_metadata"):raise ValueError("Release candidate lacks source rights metadata: "+channel)
        release=common["releases"].to_pylist()[0]
        expected="private" if channel=="full" else "public"
        if release["distribution"]!=expected:raise ValueError("Distribution mismatch")
        ids[channel]=set(common["datasets"]["dataset_id"].to_pylist())
        if channel=="public" and any(v=="private" for v in common["sources"]["access"].to_pylist()):raise ValueError("Public candidate contains private source access")
        reports[channel]={"datasets":len(common["datasets"]),"participants":len(common["participant_records"]),"native_tables":len(native["tables"]),"fingerprint":release["schema_fingerprint"]}
    if not ids["public"]<=ids["full"]:raise ValueError("Public scope cannot expand full dataset scope")
    return reports

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--output",type=Path)
    p.add_argument("--source-registry",type=Path)
    p.add_argument("--version",default="working")
    a=p.parse_args(argv)
    result=build_local(a.root,a.output,version=a.version,source_registry=a.source_registry) if a.output else build_current(a.root,source_registry=a.source_registry)
    print(result)
if __name__=="__main__":main()
