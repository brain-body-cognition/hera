#!/usr/bin/env python3
"""Generate HERA's scale overview from verified HaRD bundle receipts."""
import argparse
import json
from pathlib import Path
import duckdb
import hard_data

START = "<!-- archive-scale:begin -->"
END = "<!-- archive-scale:end -->"
LANGUAGE_NAMES = {
    "ady":"Adyghe","cs":"Czech","da":"Danish","de":"German","el":"Greek",
    "en":"English","es":"Spanish","et":"Estonian","eu":"Basque","fa":"Persian",
    "fi":"Finnish","he":"Hebrew","hi":"Hindi","is":"Icelandic","it":"Italian",
    "ja":"Japanese","ko":"Korean","mn":"Mongolian","nl":"Dutch","no":"Norwegian",
    "pt":"Portuguese","ru":"Russian","sr":"Serbian","tr":"Turkish","zh":"Chinese",
}


def summarise(bundle):
    bundle=Path(bundle).resolve()
    common=hard_data.read_release(bundle)
    native=hard_data.read_native_manifest(bundle)
    reading= native["tables"]["reading_events"]
    with duckdb.connect() as con:
        con.read_parquet(str(bundle/reading["path"])).create_view("reading_events")
        languages=con.execute("""
            SELECT text_lang, count(*) FROM reading_events
            WHERE text_lang IS NOT NULL AND trim(text_lang)<>'' GROUP BY 1 ORDER BY 1
        """).fetchall()
        grains=con.execute("SELECT observation_grain, count(*) FROM reading_events GROUP BY 1 ORDER BY 1").fetchall()
    assert sum(n for _,n in grains)==reading["rows"]
    release=common["releases"].to_pylist()[0]
    return {
        "distribution":release["distribution"],
        "release_revision":release["revision"],
        "common_manifest_sha256":hard_data.file_sha256(bundle/"manifest.json"),
        "native_manifest_sha256":hard_data.file_sha256(bundle/"native-manifest.json"),
        "source_components":len(common["datasets"]),
        "source_reader_records":len(common["participant_records"]),
        "identified_participant_records":len(common["participants"]),
        "reading_observations":reading["rows"],
        "fixation_events":native["tables"]["fixation_events"]["rows"],
        "text_units":native["tables"]["texts"]["rows"],
        "trial_designs":native["tables"]["reading_trial_details"]["rows"],
        "outcomes":len(common["outcomes"]),
        "text_language_counts":dict(languages),
        "text_language_count":len(languages),
        "observation_grains":dict(grains),
    }


def markdown(public, full=None):
    if public["distribution"]!="public":
        raise ValueError("The downloadable collection must be the public distribution")
    def millions(n,digits=1):return f"{n/1_000_000:.{digits}f} million"
    names=sorted(LANGUAGE_NAMES.get(code,code) for code in public["text_language_counts"])
    breadth=", ".join(names[:-1])+(" and "+names[-1] if len(names)>1 else names[0]) if names else ""
    block = (f'**Public dataset:** {public["source_components"]} harmonised corpora and experimental datasets · '
             f'{public["text_language_count"]} languages · {millions(public["reading_observations"])} '
             f'reading observations · {millions(public["fixation_events"])} fixations.')
    if breadth:
        block += "\n\nPublic texts span "+breadth+"."
    if full is None:
        return block
    if full["distribution"]!="private":
        raise ValueError("Expected the complete authorised distribution for aggregate catalogue counts")
    return (block+"\n\n"
            f'The complete source collection spans {full["source_components"]} corpora and experimental datasets across '
            f'{full["text_language_count"]} languages, with {millions(full["reading_observations"],0)} '
            f'reading observations and {millions(full["fixation_events"])} fixations. '
            'Other data can be incorporated locally from original deposits, subject to source access terms.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--public",type=Path,required=True)
    p.add_argument("--full",type=Path,help="Optional complete authorised bundle (aggregate counts only)")
    p.add_argument("--readme",type=Path,help="Update the generated scale block between its markers")
    p.add_argument("--json-output",type=Path,help="Save exact counts and manifest identities")
    a=p.parse_args(argv)
    public=summarise(a.public);full=summarise(a.full) if a.full else None
    block=markdown(public,full)
    if a.json_output:
        a.json_output.write_text(json.dumps({"public":public,**({"full":full} if full else {})},indent=2,sort_keys=True)+"\n")
    if a.readme:
        text=a.readme.read_text()
        if text.count(START)!=1 or text.count(END)!=1 or text.index(START)>text.index(END):
            raise ValueError("Expected one generated archive-scale block")
        start=text.index(START)+len(START);end=text.index(END)
        a.readme.write_text(text[:start]+"\n"+block+"\n"+text[end:])
    print(block)


if __name__=="__main__":main()
