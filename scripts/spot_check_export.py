"""Spot-check exported JSON against pipeline computation.

Runs the same prediction the export script ran and compares quantiles,
year axes, and observed data to verify the export is correct.

Usage:
    python scripts/spot_check_export.py [--unit NY] [--export-dir webapp/data]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from alignment import extend_years
from config import RuntimeConfig
from input.standardized_runtime import StandardizedBundle
from runner import run_prediction


def check_close(name: str, a: np.ndarray, b: np.ndarray, atol: float = 1e-10) -> bool:
    match = np.allclose(a, b, atol=atol)
    max_diff = np.max(np.abs(np.asarray(a) - np.asarray(b)))
    status = "PASS" if match else "FAIL"
    print(f"  [{status}] {name}: max_diff={max_diff:.2e}")
    return match


def main():
    parser = argparse.ArgumentParser(description="Spot-check exported JSON")
    parser.add_argument("--unit", default="NY")
    parser.add_argument("--export-dir", type=Path, default=Path("webapp/data"))
    parser.add_argument("--n-samples", type=int, default=500)
    parser.add_argument("--seed", type=int, default=123)
    args = parser.parse_args()

    baseline_path = args.export_dir / "results" / "baseline" / f"{args.unit}.json"
    if not baseline_path.exists():
        print(f"Missing: {baseline_path}", file=sys.stderr)
        return 1

    with open(baseline_path) as f:
        exported = json.load(f)

    print(f"Running pipeline for {args.unit} ({args.n_samples} samples, seed={args.seed})...")
    cfg = RuntimeConfig(
        mode="uncertainty",
        scenario_mode="baseline",
        unit_ids=[args.unit],
        n_samples=args.n_samples,
        seed=args.seed,
        show_progress=False,
    )
    out = run_prediction(cfg)
    unc_res = out.results[args.unit]

    all_pass = True

    print("\nSEM quantiles:")
    sem_stack = np.asarray([s.sem_trajectory for s in unc_res.samples], dtype=float)
    sem_q025, sem_q50, sem_q975 = np.quantile(sem_stack, [0.025, 0.5, 0.975], axis=0)

    for i, var in enumerate(out.v_names):
        all_pass &= check_close(f"{var} q025", sem_q025[i], exported["sem"]["baseline"][var]["q025"])
        all_pass &= check_close(f"{var} q50", sem_q50[i], exported["sem"]["baseline"][var]["q50"])
        all_pass &= check_close(f"{var} q975", sem_q975[i], exported["sem"]["baseline"][var]["q975"])

    print("\nCDC quantiles:")
    for metric in ["diagnosed", "incidence", "prep_on_count"]:
        cdc_stack = np.asarray([getattr(s.cdc_output, metric) for s in unc_res.samples], dtype=float)
        cdc_q025, cdc_q50, cdc_q975 = np.quantile(cdc_stack, [0.025, 0.5, 0.975], axis=0)
        all_pass &= check_close(f"{metric} q025", cdc_q025, exported["cdc"]["baseline"][metric]["q025"])
        all_pass &= check_close(f"{metric} q50", cdc_q50, exported["cdc"]["baseline"][metric]["q50"])
        all_pass &= check_close(f"{metric} q975", cdc_q975, exported["cdc"]["baseline"][metric]["q975"])

    print("\nYear axes:")
    bundle = StandardizedBundle(Path("standardized_input.npz"))
    sem_years = extend_years(bundle.sem_pred_years, sem_stack.shape[2])
    all_pass &= check_close("SEM years", sem_years, exported["sem"]["years"])
    all_pass &= check_close("CDC years", out.years, exported["cdc"]["years"])

    print("\nObserved data:")
    units = bundle.build_units()
    unit = units[args.unit]
    for var in out.v_names:
        if var in exported["sem"]["observed"]:
            obs = exported["sem"]["observed"][var]
            all_pass &= check_close(f"{var} obs years", unit.amis_years, obs["years"])
            all_pass &= check_close(f"{var} obs values", unit.get_amis(var), obs["values"])

    print(f"\n{'ALL CHECKS PASSED' if all_pass else 'SOME CHECKS FAILED'}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
