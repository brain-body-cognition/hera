"""Register HERA's existing bibliography as canonical HaRD CSL citations."""
from __future__ import annotations
from collections import defaultdict
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import hard_data

ROOT = Path(__file__).resolve().parents[1]
METADATA = ROOT / "sources/study_metadata"
ARCHIVE_KEY = "hera2026archive"


def _doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", str(value or "").strip(), flags=re.I)
    return value.casefold() if re.fullmatch(r"10\.\d{4,9}/\S+", value) and ";" not in value else None


def _title(value):
    return " ".join(str(value or "").casefold().split())


def _identity(item):
    return ("doi", _doi(item.get("DOI"))) if _doi(item.get("DOI")) else ("key", item["id"])


def _load(metadata=METADATA):
    records = json.loads((metadata / "citations.csl.json").read_text())
    keys = json.loads((metadata / "citation-keys.json").read_text())
    refs = {r["id"]: r for r in records}
    if len(refs) != len(records) or ARCHIVE_KEY not in refs:
        raise ValueError("Invalid HERA citation inventory")
    for corpus, required in keys.items():
        if not required or any(k not in refs for k in required):
            raise ValueError(f"Missing source bibliography entry for {corpus}")
    by_identity = {}
    for ref in records:
        identity = _identity(ref)
        comparable = {k: v for k, v in ref.items() if k != "id"}
        if identity in by_identity:
            previous = {k: v for k, v in by_identity[identity].items() if k != "id"}
            if comparable != previous:
                raise ValueError(f"Conflicting bibliography entries for {identity[1]}")
        else:
            by_identity[identity] = ref
    return refs, keys, by_identity


def _structured(publication, ref):
    # Canonical DOI/title/year fields and structured CSL describe one exact work.
    record = dict(ref, id=publication["publication_id"])
    year = record.get("issued", {}).get("date-parts", [[]])[0]
    publication.update(title=record.get("title"), doi=record.get("DOI"),
                       url=record.get("URL"), publication_year=year[0] if year else None,
                       citation=hard_data.canonical_json(record))


def _locator(value):
    # Use an exact single public repository locator. Never choose among multiple
    # sources or record a signed/private access query as a citation URL.
    value = str(value or "").strip()
    if not value or re.search(r"[;\s]|[?&](?:view_only|access_token|auth_token|token|signature)=", value, re.I):
        return None
    parsed = urlsplit(value)
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def add_citations(common, corpus_rows, snapshots, study_ids, access, *, metadata=METADATA):
    """Add exact required-work links for the installed corpus components.

    `corpus_rows` retain source bibtex_key and repository metadata. The curated
    catalogue supplies an exact fallback for known corpora. Unresolved source
    scopes remain unresolved: no citation is propagated to a guessed experiment.
    Existing principal-publication IDs are retained where the DOI/title matches.
    """
    refs, keymap, grouped = _load(metadata)
    publications = common.setdefault("publications", [])
    previous = {r["publication_id"]: r for r in publications}
    by_doi = defaultdict(list)
    by_title = defaultdict(list)
    for identity, ref in grouped.items():
        if identity[0] == "doi":
            by_doi[identity[1]].append(identity)
        if ref.get("title"):
            by_title[_title(ref["title"])].append(identity)
    existing = defaultdict(list)
    for publication in publications:
        doi = _doi(publication.get("doi"))
        match = by_doi.get(doi, []) if doi else by_title.get(_title(publication.get("title")), [])
        if len(match) == 1:
            identity = match[0]
            _structured(publication, grouped[identity])
            existing[identity].append(publication["publication_id"])
        else:
            # A recorded principal source may lack a structured bibliography
            # match; retain its exact known metadata, without invented authors.
            record = {"id": publication["publication_id"], "type": "document"}
            for field, key in (("title", "title"), ("doi", "DOI"), ("url", "URL")):
                if publication.get(field):
                    record[key] = publication[field]
            if publication.get("publication_year"):
                record["issued"] = {"date-parts": [[publication["publication_year"]]]}
            publication["citation"] = hard_data.canonical_json(record)
    source_ids = {r["source_id"] for r in common.setdefault("sources", [])}
    links = common.setdefault("source_links", [])
    study_links = common.setdefault("study_sources", [])
    for corpus, source in sorted(corpus_rows.items()):
        raw = source.get("bibtex_key")
        keys = [k.strip() for k in str(raw or "").split(";") if k.strip()]
        if not keys:
            keys = keymap.get(corpus, [])
        if any(k not in refs for k in keys):
            raise ValueError(f"Unregistered bibliography key for {corpus}: {[k for k in keys if k not in refs]}")
        if corpus in keymap and set(keys) != set(keymap[corpus]):
            raise ValueError(f"Native and curated HERA bibliography keys disagree for {corpus}")
        for citation_key in dict.fromkeys([ARCHIVE_KEY, *keys]):
            identity = _identity(refs[citation_key])
            ref = grouped[identity]
            candidates = sorted(existing.get(identity, []))
            if candidates:
                pid = candidates[0]
            else:
                pid = hard_data.stable_id("hera-pub", identity[1] if identity[0] == "doi" else "bibtex:"+identity[1])
                publication = previous.get(pid)
                if publication is None:
                    publication = {"publication_id": pid}
                    publications.append(publication)
                    previous[pid] = publication
                _structured(publication, ref)
                existing[identity].append(pid)
            cid = hard_data.stable_id("hera-citation-source", pid)
            if cid not in source_ids:
                source_ids.add(cid)
                common["sources"].append({"source_id":cid,"source_type":"bibliography_reference",
                    "publication_id":pid,"title":ref.get("title"),"url":ref.get("URL"),
                    "local_ref":"references.bib#"+ref["id"],"access":access})
            links.append({"from_source_id":snapshots[corpus],"to_source_id":cid,"relation":"References"})
            if study_ids.get(corpus):
                study_links.append({"study_id":study_ids[corpus],"source_id":cid,"relation":"References",
                                    "source_scope":"Explicit HERA source bibliography only"})
        locator = _locator(source.get("source_repository_url"))
        if locator:
            lid = hard_data.stable_id("hera-citation-locator",corpus,locator)
            if lid not in source_ids:
                source_ids.add(lid)
                common["sources"].append({"source_id":lid,"source_type":"citation_locator",
                    "title":"Original source repository: "+corpus,"url":locator,"access":access})
            links.append({"from_source_id":snapshots[corpus],"to_source_id":lid,"relation":"IsReferencedBy"})
    # Multiple HERA components may share one exact study and one publication.
    # Deduplicate identical primary-key links without collapsing independent works.
    for name in ("source_links","study_sources"):
        primary=hard_data.CONTRACT[name]["pk"]
        seen={}
        for row in common[name]:
            key=tuple(row.get(k) for k in primary)
            if key in seen and seen[key]!=row:
                raise ValueError(f"Conflicting citation relation in {name}: {key}")
            seen[key]=row
        common[name]=list(seen.values())


def standard_source_receipts(metadata):
    """Declare all HERA source/provenance files in the shared download receipt list."""
    receipts = {}
    items = list(metadata.get("source_receipts", []))
    items += list(metadata.get("preserved_metadata", {}).values())
    if metadata.get("input_metadata"):
        items.append(metadata["input_metadata"])
    for row in items:
        path = row["path"]
        if path in receipts and receipts[path] != row:
            raise ValueError(f"Conflicting HERA source receipt: {path}")
        receipts[path] = row
    return [receipts[k] for k in sorted(receipts)]


def refresh_bundle(bundle, output):
    """Copy a previously verified bundle, changing only citation relations/metadata.

    Existing scientific rows and native files remain byte-identical. Requires
    the original HERA native-input metadata and dataset/source relations.
    """
    import hashlib, os, shutil
    import pyarrow.parquet as pq

    bundle, output = Path(bundle).resolve(), Path(output).resolve()
    if output.exists() or output.is_relative_to(bundle) or bundle.is_relative_to(output):
        raise ValueError("Use a distinct new metadata-refresh bundle")
    hard_data.read_release(bundle)
    hard_data.read_native_manifest(bundle)
    original = json.loads((bundle/"native-input-metadata.json").read_text())
    manifest = json.loads((bundle/"manifest.json").read_text())
    native = json.loads((bundle/"native-manifest.json").read_text())
    names=("publications","sources","source_links","study_sources")
    common={n:pq.read_table(bundle/"tables"/(n+".parquet")).to_pylist() for n in names}
    aliases=pq.read_table(bundle/"tables/dataset_aliases.parquet").to_pylist()
    snapshots={r["source_namespace"]:r["source_id"] for r in aliases if r["archive_name"]=="HERA"}
    study_ids={}
    for corpus, snapshot in snapshots.items():
        exact={r["study_id"] for r in common["study_sources"] if r["source_id"]==snapshot
            and r["relation"]=="IsDerivedFrom" and r["source_scope"]=="Frozen HERA native study component"}
        if len(exact)!=1:
            raise ValueError(f"Missing or ambiguous exact HERA study scope for {corpus}")
        study_ids[corpus]=next(iter(exact))
    rows={c:original[c]["corpus_metadata"] for c in snapshots}
    if set(rows)!=set(original):
        raise ValueError("Native metadata corpus inventory differs")
    add_citations(common,rows,snapshots,study_ids,manifest["release"]["distribution"])
    work=output.with_name(output.name+".building")
    if work.exists():
        raise FileExistsError(work)
    shutil.copytree(bundle,work,copy_function=os.link)
    def write_json(path, value):
        temp=path.with_name(path.name+".citation-refresh")
        temp.write_text(json.dumps(value,indent=2,sort_keys=True,ensure_ascii=False)+"\n")
        os.replace(temp,path)
    def rewrite(name,table):
        p=work/"tables"/(name+".parquet")
        temp=p.with_name(p.name+".citation-refresh")
        pq.write_table(table,temp,compression="zstd")
        os.replace(temp,p)
        manifest["tables"][name].update(sha256=hard_data.file_sha256(p), rows=len(table))
    try:
        for n in names:rewrite(n,hard_data.table(n,common[n]))
        coverage=pq.read_table(bundle/"tables/release_coverage.parquet").to_pylist()
        changed=False
        for row in coverage:
            if row["table_name"] in names and common[row["table_name"]] and row["availability"]!="present":
                row["availability"]="present";changed=True
        if changed:
            rewrite("release_coverage",hard_data.table("release_coverage",coverage))
            manifest["coverage"]=coverage
        write_json(work/"manifest.json",manifest)
        native["common_manifest_sha256"]=hard_data.file_sha256(work/"manifest.json")
        native["metadata"]["source_receipts"]=standard_source_receipts(native["metadata"])
        write_json(work/"native-manifest.json",native)
        hard_data.read_release(work)
        hard_data.read_native_manifest(work)
        changed_files={"manifest.json","native-manifest.json",*(f"tables/{n}.parquet" for n in names)}
        if changed:changed_files.add("tables/release_coverage.parquet")
        for p in bundle.rglob("*"):
            if p.is_file() and p.relative_to(bundle).as_posix() not in changed_files:
                if hard_data.file_sha256(p)!=hard_data.file_sha256(work/p.relative_to(bundle)):
                    raise ValueError(f"Unrelated archive file changed: {p.relative_to(bundle)}")
        work.rename(output)
    except BaseException:
        shutil.rmtree(work,ignore_errors=True)
        raise
    return output
