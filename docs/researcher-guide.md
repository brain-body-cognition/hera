# Working with HERA

HERA stores shared research metadata and specialist reading observations as HaRD-compatible Parquet relations. The same tables are available from an installed archive or a hosted release.

## Query the hosted archive

Use the immutable release revision associated with the installed HERA software. The shared HaRD reader opens DuckDB views over the hosted Parquet files, so a query need not download the complete archive.

```python
import hard_data
from scripts.download_hard import release_pin

pin = release_pin()
with hard_data.connect_remote(pin["repository"], pin["revision"]) as con:
    con.sql("SELECT source_namespace, dataset_id FROM dataset_aliases ORDER BY 1").show()
```

HaRD resolves the release revision and checks its manifests and file inventory. Remote queries stream data as needed; they do not hash every data file. For a fully verified local copy, run:

```sh
hera-download --output hera-bundle
hard-data validate hera-bundle
```

The generic `hard-data download` and `hard-data remote-sql` commands also accept a repository and its release revision. HERA's monolithic tables are downloaded together.

## Query a local archive

```python
import hard_data

with hard_data.connect("hera-bundle") as con:
    print(con.sql("""
        SELECT a.source_namespace AS corpus,
               count(DISTINCT e.participant_record_id) AS reader_records,
               avg(e.gd) FILTER (WHERE e.gd > 0) AS mean_gaze_ms
        FROM reading_events e
        JOIN dataset_aliases a USING(dataset_id)
        WHERE e.observation_grain = 'word'
        GROUP BY 1 ORDER BY 1
    """))
```

Reader records, word observations, fixation sequences and experimental outcomes are different units. For inferential comparisons, use the source study's measurement definitions and design. The [cross-study frequency example](../examples/cross_study_frequency.py) fits separate models with crossed reader and word intercepts.

The Parquet files also work directly with DuckDB in R or Julia. Shared study, participant, measurement and outcome relations are in `tables/`; reading-specific relations are in `domain/`.

## Cite the data used

```python
from hard_data import cite

print(cite("hera-bundle", "provo", "meco_l2", format="apa"))
print(cite("hera-bundle", "provo", "meco_l2", format="bibtex"))
```

Use corpus aliases or canonical dataset IDs. The archive's exact source references are resolved and deduplicated. APA and BibTeX formatting require Pandoc; `format="csljson"` returns structured references without Pandoc. Original-source rights and attribution accompany each distribution.

## Import an original study

Obtain the original files under the study's source access terms and use the HERA adapter for that corpus. For example:

```sh
hera-ingest --dataset spacing --source-dir /path/to/author/files --output spacing-bundle
```

HaRD creates and validates a fresh local archive; the HERA adapter supplies the reading-specific interpretation and source lineage. The author files and a downloaded HERA archive remain unchanged. Query the new bundle using the same HaRD connection.

For new or unpublished research, use the [HaRD adapter toolkit](https://github.com/brain-body-cognition/hard) to develop a source adapter and retain the resulting bundle locally. Existing HERA adapters provide examples of reading-specific source interpretation.
