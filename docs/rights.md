# Rights and attribution

HERA combines materials from independent research groups. Each component retains
its original source conditions and citation. Downloading an aggregate archive
does not replace those conditions with a single blanket data licence.

The installed `provenance/source_rights.csv` records the original licence,
public-inclusion decision, evidence and any separate stimulus terms. The public
and full data distributions have distinct scopes. The public core includes the
components selected for redistribution. Private collaborator access follows the
applicable source permissions.

HERA uses the original dataset licence where one is explicitly stated. For a public OSF dataset explicitly associated with a CC BY 4.0 paper, if no separate dataset licence is stated and no contrary terms are known, HERA presumes CC BY 4.0 for the associated data. Record this as **inferred CC BY 4.0**, never as an explicitly granted dataset licence; retain the original empty licence field, source and paper links, dated evidence and attribution to original authors and deposit. Distinguish separately licensed materials, copyrighted stimuli and reference resources. Explicit contrary terms, access restrictions, or other known rights/consent limitations take precedence and require targeted review; do not infer away those terms. This is HERA's documented reuse policy, not a legally verified grant.

OneStop's original Usage Notes specify **CC BY 4.0** for eye-tracking and
questionnaire data and **CC BY-SA 4.0** for source texts and auxiliary text
annotations. The source-rights table records both, and applicable text
modifications must retain attribution and share-alike conditions.

Shared reference resources are reviewed independently of the eye-tracking study
that uses them. The public core retains the common schema and licensed wordfreq and CMUdict features with their
original notices, recalculates vocabulary counts for its own study selection and
identifies withheld reference features in
`provenance/distribution_scope.json`. The complete collaborator distribution
retains the full canonical reference tables.

The source-ingestion command builds a separate canonical bundle from locally authorised
original source files. Its redistribution conditions may differ from the downloaded public core.

## Citations

Use the common `publications`, `study_sources` and `sources` tables to identify
original study references, and consult the source attribution in the installed bundle.
Record the exact HERA release, distribution and dataset revision with the analysis.

Software copyright and constituent data rights are separate. See [NOTICE](../NOTICE.md)
for the status of this software distribution.
