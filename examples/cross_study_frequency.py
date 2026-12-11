#!/usr/bin/env python3
"""Compare two within-study frequency associations without pooling L1 and L2 designs."""
import argparse
from pathlib import Path

import hard_data
import numpy as np
import statsmodels.formula.api as smf


def analyse(bundle):
    sql = Path(__file__).with_name("cross_study_frequency.sql").read_text(encoding="utf-8")
    with hard_data.connect(bundle) as con:
        version = con.execute("SELECT archive_name, version, distribution, revision FROM releases").df()
        data = con.execute(sql).df()
    results = {}
    for corpus in ("provo", "meco_l2"):
        sample = data[data["corpus"] == corpus].copy()
        if len(sample) < 200 or sample.reader.nunique() < 10 or sample.item.nunique() < 10:
            raise ValueError(f"{corpus} has insufficient eligible observations")
        sample["log_gd"] = np.log(sample.gd)
        sample["frequency_c"] = sample.zipf - sample.zipf.mean()
        sample["length_c"] = sample.word_length - sample.word_length.mean()
        sample["shared_group"] = "all"
        fit = smf.mixedlm(
            "log_gd ~ frequency_c + length_c", data=sample, groups="shared_group",
            re_formula="0", vc_formula={"reader":"0+C(reader)","item":"0+C(item)"},
            use_sparse=True,
        ).fit(reml=False, method="lbfgs", maxiter=150, disp=False)
        if not fit.converged:
            raise RuntimeError(f"Mixed model did not converge for {corpus}")
        results[corpus] = {
            "observations": len(sample), "readers": sample.reader.nunique(),
            "items": sample.item.nunique(),
            "frequency_beta": float(fit.fe_params["frequency_c"]),
            "frequency_se": float(fit.bse["frequency_c"]),
            "length_beta": float(fit.fe_params["length_c"]),
        }
    return version, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path("hera-bundle"))
    args = parser.parse_args()
    if not (args.bundle / "manifest.json").is_file():
        parser.error("Download HERA first, or supply --bundle")
    version, estimates = analyse(args.bundle)
    print("HERA release:", version.to_string(index=False))
    print("Independent study-specific models, log first-pass gaze durations")
    for study, row in estimates.items():
        b, se = row["frequency_beta"], row["frequency_se"]
        print(f"{study}: {row['observations']} observations, "
              f"{row['readers']} source readers, {row['items']} lexical types, "
              f"frequency beta={b:.4f}, SE={se:.4f}, "
              f"95% Wald CI [{b-1.96*se:.4f},{b+1.96*se:.4f}]")
    a, b = estimates["provo"], estimates["meco_l2"]
    difference = b["frequency_beta"] - a["frequency_beta"]
    difference_se = np.hypot(a["frequency_se"], b["frequency_se"])
    print(f"MECO L2 minus Provo descriptive difference: {difference:.4f}, "
          f"approx. SE={difference_se:.4f}")
    print("Study, participant population and language status are confounded. "
          "This selected-sample contrast is descriptive, not a causal L1/L2 comparison.")


if __name__ == "__main__":
    main()
