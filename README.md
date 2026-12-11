<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hera/main/docs/assets/logos/hera-lockup-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hera/main/docs/assets/logos/hera-lockup-light.svg">
  <img alt="HERA" src="https://raw.githubusercontent.com/brain-body-cognition/hera/main/docs/assets/logos/hera-lockup-light.svg" width="220">
</picture>

Eye-tracking research on reading encompasses many languages, writing systems, texts and experimental manipulations, yet its data are dispersed across individual studies and corpora. HERA (Harmonised Eye-tracking & Reading Archive) brings these resources together to support research drawing on evidence across laboratories and languages.

HERA combines naturalistic reading corpora and controlled experiments, linking word-level reading behaviour and individual fixations to readers, texts, linguistic properties and experimental conditions. Researchers can investigate how word frequency, predictability and language proficiency shape reading, compare patterns across writing systems, and relate eye movements to learning and comprehension.

HERA uses [HaRD (Harmonised Research Data)](https://github.com/brain-body-cognition/hard) for common study, participant, measurement and source information, with specialist tables for reading behaviour and linguistic data. Researchers can extend the public collection with independently obtained research data through source adapters, or use the HaRD adapter toolkit to develop their own private datasets.

<!-- archive-scale:begin -->
**Public dataset:** 40 harmonised corpora and experimental datasets · 14 languages · 22.7 million reading observations · 3.9 million fixations.

Public texts span Adyghe, Chinese, Czech, Danish, Dutch, English, German, Hindi, Italian, Mongolian, Persian, Russian, Spanish and Turkish.

The complete source collection spans 74 corpora and experimental datasets across 25 languages, with 32 million reading observations and 8.3 million fixations. Other data can be incorporated locally from original deposits, subject to source access terms.
<!-- archive-scale:end -->

The public collection covers Latin, Cyrillic, Chinese characters, traditional Mongolian, Devanagari and Perso-Arabic writing systems, including first- and second-language reading.

## Hosted public dataset on Hugging Face

The redistributable public archive is [brain-body-cognition/hera](https://huggingface.co/datasets/brain-body-cognition/hera). HERA's data are stored in versioned Parquet files. Download the data revision corresponding to the software release, with file verification.

## Quick start

Install the reader and download a matching dataset revision:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install \
  "harmonised-research-data[remote] @ https://github.com/brain-body-cognition/hard/releases/download/v0.3.0/harmonised_research_data-0.3.0-py3-none-any.whl" \
  https://github.com/brain-body-cognition/hera/releases/download/v0.4.0/hera_reading-0.4.0-py3-none-any.whl
hera-download --output hera-bundle
```

The downloader uses the matching immutable dataset revision for this software release and HaRD verifies the complete local archive. To explore the hosted catalogue without downloading all its data, use HaRD’s remote reader (see the [researcher guide](docs/researcher-guide.md)).

| I want to | Start with |
|---|---|
| Download the version-pinned public archive | `hera-download --output hera-bundle` |
| Query the hosted public archive | `hard_data.connect_remote(...)` |
| Query in Python | `hard_data.connect("hera-bundle")` |
| Query in R | DuckDB reads the Parquet tables directly |
| Find reading times, skipping and regressions | `reading_events` |
| Analyse individual fixations | `fixation_events` |
| Investigate words, texts and linguistic properties | `texts`, `text_tokens` and lexical tables |
| Analyse learning and comprehension | `outcomes` and `outcome_links` |
| Add original studies locally | `hera-ingest` |
| Cite the studies I used | `hard_data.cite(con, ..., format="apa")` or `format="bibtex"` |

## Why Parquet, DuckDB and HaRD

- **Parquet** stores every canonical table in compact, typed, column-oriented files readable from Python, R and Julia. Individual files can be queried without unpacking a multi-gigabyte archive.
- **DuckDB** runs SQL directly on those Parquet files in-process with no database server to install.
- **HaRD** connects reading observations to the shared study, design, participant, measurement and source information used across research archives.

## Run an analysis

Word-, region- and fixation-level observations retain their original measurement definitions and experimental context. This example summarises gaze duration for word-level observations across corpora:

```python
import hard_data

with hard_data.connect("hera-bundle") as con:
    print(con.sql("""
        SELECT a.source_namespace AS corpus,
               count(DISTINCT e.participant_record_id) AS reader_records,
               count(*) AS word_observations,
               avg(e.gd) FILTER (WHERE e.gd > 0) AS mean_gaze_ms
        FROM reading_events e
        JOIN dataset_aliases a USING(dataset_id)
        WHERE a.archive_name = 'HERA' AND e.observation_grain = 'word'
        GROUP BY 1 ORDER BY 1
    """))
```

For an inferential example, the cross-study frequency script fits separate mixed models of first-pass log gaze duration in Provo and MECO L2. The models adjust for word length and include crossed reader and word random intercepts. They use deterministic teaching-sized samples rather than treating all word observations as independent.

```sh
git clone --branch v0.4.0 https://github.com/brain-body-cognition/hera.git
python -m pip install 'hera-reading[analysis] @ https://github.com/brain-body-cognition/hera/releases/download/v0.4.0/hera_reading-0.4.0-py3-none-any.whl'
python hera/examples/cross_study_frequency.py --bundle hera-bundle
```

The models estimate the association of word frequency with gaze duration within each corpus.

## Add original studies locally

The source catalogue identifies original datasets and their access terms. With authorised copies of a study's original files, use the appropriate source adapter to build a separate HaRD data bundle. For example:

```sh
hera-ingest --dataset spacing --source-dir /path/to/author/files \
  --output spacing-bundle
```

The source's original observations, design and measurement information are retained in the same schema. Your own unpublished data can be kept locally and harmonised using [HaRD's adapter toolkit](https://github.com/brain-body-cognition/hard/blob/main/docs/adapter-toolkit.md).

## Cite HERA and the studies you used

Cite HERA and every original dataset used in your analysis. HaRD retrieves the linked source references:

```python
import hard_data

with hard_data.connect("hera-bundle") as con:
    print(hard_data.cite(con, "provo", "meco_l2", format="apa"))
    print(hard_data.cite(con, "provo", "meco_l2", format="bibtex"))
```

The result includes all required references for the selected corpora, with duplicates removed. Install [Pandoc](https://pandoc.org/) for formatted APA or BibTeX references. [CITATION.cff](CITATION.cff) and the full original [bibliography](references.bib) are also available. The HERA software and documentation are [MIT licensed](LICENSE); source-specific conditions remain attached to the data. See [rights and attribution](docs/rights.md).

## Companion projects

| Project | Purpose |
| --- | --- |
| <a href="https://github.com/brain-body-cognition/hard"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hard/main/docs/assets/logos/hard-lockup-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/hard/main/docs/assets/logos/hard-lockup-light.svg"><img src="https://raw.githubusercontent.com/brain-body-cognition/hard/main/docs/assets/logos/hard-lockup-light.svg" width="116" alt="HaRD"></picture></a> | Shared specification and Python tools for research data, study designs and statistical results. |
| <a href="https://github.com/brain-body-cognition/harp"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/harp/main/docs/assets/logos/harp-lockup-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/harp/main/docs/assets/logos/harp-lockup-light.svg"><img src="https://raw.githubusercontent.com/brain-body-cognition/harp/main/docs/assets/logos/harp-lockup-light.svg" width="116" alt="HARP"></picture></a> | Harmonised respiratory physiology, linking recordings, breath cycles, experimental tasks and behavioural outcomes. |
| <a href="https://github.com/brain-body-cognition/GenMA"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/brain-body-cognition/GenMA/main/docs/assets/logos/genma-lockup-dark.svg"><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/brain-body-cognition/GenMA/main/docs/assets/logos/genma-lockup-light.svg"><img src="https://raw.githubusercontent.com/brain-body-cognition/GenMA/main/docs/assets/logos/genma-lockup-light.svg" width="116" alt="GenMA"></picture></a> | Generative meta-analysis of compatible experimental results, using HaRD as an input and output format. |
