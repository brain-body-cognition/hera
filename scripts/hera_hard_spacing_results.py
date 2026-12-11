"""Source-backed spacing experiment summaries in the common HaRD contract.

No reading/exposure link is joined in the aggregate: each original post-test
response counts once. This example is installed only in authorised private
builds until its results' redistribution scope is explicitly reviewed.
"""
from pathlib import Path
from collections import defaultdict
import math
import statistics as stats
import hard_data

PHASES = {"orthChoice": "Orthographic choice", "spellingToDictation": "Spelling to dictation"}
DATASET = "hera:spacing"


def add_spacing_results(db, tables, common, revision):
    """Add paired effects and descriptive cell moments to canonical tables."""
    existing = db.execute("""
        SELECT DISTINCT t.phase
        FROM outcomes_map o JOIN old_outcomes t
          ON t.study_id=o.c AND t.outcome_id=o.native_outcome_key
        WHERE o.c='spacing' AND o.outcome_name='orthographic_accuracy'
    """).fetchall()
    if not existing:
        return
    # Read only the one study; never materialise the full archive in Python.
    raw = db.execute("""
        SELECT t.phase, o.participant_id, o.participant_record_id, t.condition,
               t.item_id, o.outcome_id, o.source_id, o.value
        FROM outcomes_map o JOIN old_outcomes t
          ON t.study_id=o.c AND t.outcome_id=o.native_outcome_key
        WHERE o.c='spacing' AND o.outcome_name='orthographic_accuracy'
              AND o.value IS NOT NULL AND isfinite(o.value)
        ORDER BY t.phase, o.participant_id, t.condition, t.item_id
    """).fetchall()
    if not raw:
        return
    data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    seen = set()
    for phase, pid, record_id, condition, item, outcome_id, source_id, value in raw:
        if not pid or not record_id or condition not in ("spaced", "massed") or value not in (0, 1):
            raise ValueError("Unresolved spacing outcome context/code")
        key = phase, pid, condition, item
        if key in seen:
            raise ValueError("Duplicate participant/phase/condition/item spacing response")
        seen.add(key)
        data[phase][pid][condition].append((value, outcome_id, source_id))
    # The source census resolves one experiment and one recruited parent sample.
    experiment = next(r for r in common["experiments"] if r["experiment_label"] == "spacing")
    parents = [r for r in common["samples"] if r["experiment_id"] == experiment["experiment_id"]]
    if len(parents) != 1:
        raise ValueError("Expected one source-defined spacing recruitment sample")
    parent = parents[0]
    study_id, exp_id = experiment["study_id"], experiment["experiment_id"]
    cond = {r["condition_label"]: r["condition_id"] for r in tables["conditions"].to_pylist()
            if r["dataset_id"] == DATASET}
    if not {"massed", "spaced"} <= cond.keys():
        raise ValueError("Source-backed spacing exposure conditions missing")
    base_sources = list({r["source_id"]: r for r in common["sources"]}.values())
    writer = hard_data.ResultWriter({"sources": base_sources.copy()})
    sid = hard_data.stable_id
    sha = hard_data.file_sha256(Path(__file__))
    code = sid("hera-spacing-code", sha)
    writer.add("sources", source_id=code, source_type="analysis_code",
               local_ref="scripts/hera_hard_spacing_results.py", sha256=sha, access="private")
    factor = sid("hera-factor", exp_id, "spacing")
    writer.add("factors", factor_id=factor, study_id=study_id, experiment_id=exp_id,
               factor_name="Spacing of written-word encounters", factor_type="manipulated",
               design_role="within", variable_type="categorical")
    for condition in ("massed", "spaced"):
        level = sid("hera-level", factor, condition)
        writer.add("factor_levels", level_id=level, factor_id=factor, level_label=condition)
        writer.add("condition_levels", condition_id=cond[condition], level_id=level)
    # Test mode is a between-reader factor; the contrast below varies only
    # the within-reader spacing factor. Test-mode selection is represented by
    # the analysis sample and measurement rather than duplicating exposure
    # conditions into artificial test-mode exposure cells.
    test_factor = sid("hera-factor", exp_id, "post-test-mode")
    writer.add("factors", factor_id=test_factor, study_id=study_id, experiment_id=exp_id,
               factor_name="Orthographic post-test mode", factor_type="manipulated",
               design_role="between", variable_type="categorical")
    for phase in sorted(data):
        if phase not in PHASES:
            raise ValueError(f"Unexpected orthographic test phase: {phase}")
        writer.add("factor_levels", level_id=sid("hera-level", test_factor, phase),
                   factor_id=test_factor, level_label=phase)
    analysis_samples = []
    for phase, people in sorted(data.items()):
        # Exact source phase labels are retained; don't combine test modes.
        if phase not in PHASES:
            raise ValueError(f"Unexpected orthographic test phase: {phase}")
        paired = {p: cells for p, cells in people.items() if {"massed", "spaced"} <= cells.keys()}
        n = len(paired)
        if n < 2:
            continue
        # Source-defined test mode membership: unique people, mean of observed correct items in each condition.
        x = [stats.mean(v[0] for v in cells["massed"]) for cells in paired.values()]
        y = [stats.mean(v[0] for v in cells["spaced"]) for cells in paired.values()]
        d = [b-a for a, b in zip(x, y)]
        pe = stats.mean(d)
        se = stats.stdev(d)/math.sqrt(n)
        measurement = sid("hera-analytical-measure", exp_id, phase, "participant-proportion-correct")
        sample = sid("hera-spacing-analysis-sample", revision, phase)
        contrast = sid("hera-contrast", measurement, "spaced-minus-massed")
        derivation = sid("hera-spacing-analysis", revision, sha, phase)
        writer.add("samples", sample_id=sample, study_id=study_id, experiment_id=exp_id,
                   parent_sample_id=parent["sample_id"], sample_label=PHASES[phase],
                   sample_role="analysis_sample", unit_of_analysis="participant", n_analysed=n,
                   selection_rule="Observed finite binary test outcomes; participant contributes both conditions; equal participant weights.")
        analysis_samples.append((sample, set(paired)))
        for p in paired:
            writer.add("sample_members", sample_id=sample, dataset_id=DATASET, participant_id=p)
        writer.add("measurements", measurement_id=measurement, measurement_kind="analysis_definition",
                   study_id=study_id, experiment_id=exp_id, name=PHASES[phase] + " participant accuracy",
                   description="Mean of observed correct-item responses within each participant and exposure condition.",
                   unit="proportion", observation_grain="participant_condition", scale="proportion",
                   transform="Mean of original binary orthographic_accuracy outcome")
        for source in sorted({v[2] for person in paired.values() for vs in person.values() for v in vs}):
            writer.add("measurement_sources", mapping_id=sid("hera-spacing-measure-source",measurement,source),
                       measurement_id=measurement, source_id=source, native_table="outcomes",
                       native_field="value", source_unit="binary",
                       mapping_rule="Mean of correct-item responses per reader and exposure condition")
        writer.add("contrasts", contrast_id=contrast, study_id=study_id, experiment_id=exp_id,
                   measurement_id=measurement, contrast_name="Spaced minus massed",
                   estimand="Mean within-participant difference in post-test proportion correct",
                   orientation="Positive means higher accuracy following spaced word encounters",
                   reference_scale="proportion", contrast_type="cell_mean")
        for i, condition in enumerate(("massed", "spaced")):
            writer.add("contrast_terms", contrast_id=contrast, term_order=i, term_label=condition,
                       coefficient=(-1 if i == 0 else 1), condition_id=cond[condition])
        writer.add("derivations", derivation_id=derivation, activity_type="analysis",
                   code_source_id=code, software="HERA",
                   parameters=hard_data.canonical_json({"source_revision":revision, "phase":phase,
                       "selection":"finite binary outcome, both conditions",
                       "aggregation":"equal participant weights, mean of item accuracy within condition",
                       "se":"sample SD of paired differences divided by sqrt(n)"}))
        for p, cells in paired.items():
            for condition in ("massed", "spaced"):
                for _, oid, source in cells[condition]:
                    writer.add("derivation_inputs", input_id=sid("hera-spacing-input", derivation, oid),
                               derivation_id=derivation, source_id=source, entity_table="outcomes",
                               entity_key=hard_data.canonical_json({"outcome_id":oid}))
        quantities = [hard_data.statistic("estimate", pe, unit="proportion"),
                      hard_data.statistic("se", se, unit="proportion"),
                      hard_data.statistic("n", n, count_unit="participant")]
        if se > 0:
            quantities.append(hard_data.statistic("t", pe/se, df_den=n-1, sidedness="two-sided"))
        effect = writer.result(alias=f"spacing_{phase}_paired", measurement_id=measurement,
                               sample_id=sample, contrast_id=contrast, statistics=quantities,
                               derivation_id=derivation, result_type="effect",
                               estimation_parameter="mean_difference", estimate_scale="linear",
                               test_method="paired_t", observed_direction=(1 if pe>0 else -1 if pe<0 else 0))
        cells_result = writer.result(alias=f"spacing_{phase}_cells", measurement_id=measurement,
                                     sample_id=sample, statistics=[], result_type="condition_summary",
                                     derivation_id=derivation, estimate_scale="linear")
        moments = []
        for i, (condition, v) in enumerate((("massed",x),("spaced",y))):
            m = sid("hera-spacing-moment", cells_result, condition)
            moments.append(m)
            writer.add("condition_moments", moment_id=m, result_id=cells_result,
                       sample_id=sample, condition_id=cond[condition], cell_order=i,
                       cell_label=condition, n=n, count_unit="participant",
                       mean=stats.mean(v), sd=stats.stdev(v), unit="proportion")
        a,b = sorted(moments)
        writer.add("condition_covariances", covariance_id=sid("hera-spacing-covariance", a,b),
                   moment_id_a=a,moment_id_b=b,covariance_type="participant_cell",
                   statistic_type="covariance",value=stats.covariance(x,y),unit="proportion_squared",
                   n_pair=n,count_unit="participant",derivation_id=derivation)
        writer.add("result_links", from_result_id=effect, to_result_id=cells_result,
                   relation="uses_moments")
    if len(analysis_samples) == 2:
        (a, members_a), (b, members_b) = analysis_samples
        overlap = len(members_a & members_b)
        if overlap:
            raise ValueError("Spacing post-test mode samples should be disjoint per source; observed overlap")
        writer.add("sample_links", from_sample_id=a, to_sample_id=b, relation="disjoint", overlap_n=0)
    writer.rows["sources"] = writer.rows["sources"][len(base_sources):]
    return writer.rows
