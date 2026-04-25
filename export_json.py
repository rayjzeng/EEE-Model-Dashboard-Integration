"""Export pipeline results to static JSON for the webapp dashboard.

Runs baseline + intervention scenarios via the model pipeline, computes
uncertainty quantiles, and writes JSON files matching the webapp API contract.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from alignment import extend_years
from config import RuntimeConfig
from input.standardized_runtime import StandardizedBundle
from output.types import UncertaintyOutput
from prediction.codebooks import INTERVENTION_CODEBOOK, REL_CODEBOOK
from runner import run_prediction


CDC_OUTPUT_TO_RAW = {
    "incidence": "Estimated HIV incidence (MSM)",
    "diagnosed": "HIV diagnoses",
    "prep_on_count": "PrEP",
}

CDC_METRICS = ["diagnosed", "incidence", "prep_on_count"]

SEM_LABELS = {
    "stigma_ahs": "Anticipated Healthcare Stigma",
    "stigma_gss": "General Social Stigma",
    "stigma_family": "Family Stigma",
    "out_gid": "Outness / Gender Identity Disclosure",
    "seehcp": "Seen Healthcare Provider",
    "risk_behavior": "Risk Behavior",
    "hivtest12": "HIV Testing (Past 12 Months)",
    "prep_used": "PrEP Use",
}

CDC_LABELS = {
    "diagnosed": "HIV Diagnoses",
    "incidence": "HIV Incidence",
    "prep_on_count": "PrEP Uptake",
}


@dataclass
class ScenarioDef:
    id: str
    label: str
    description: str
    state_interventions: list[str]
    relationship_interventions: list[str]


SCENARIOS = [
    ScenarioDef(
        id="reduce_ahs",
        label="Reduce Anticipated Healthcare Stigma",
        description="Reduce anticipated healthcare stigma by 1 logit unit",
        state_interventions=["reduce_ahs"],
        relationship_interventions=[],
    ),
    ScenarioDef(
        id="reduce_ahs_weaken_hivtest",
        label="Reduce AHS + Weaken Stigma→Testing Link",
        description="Reduce AHS by 1 logit unit and weaken the stigma-to-HIV-testing relationship",
        state_interventions=["reduce_ahs"],
        relationship_interventions=["weaken_stigma_to_hivtest"],
    ),
]


def run_scenario(
    scenario_mode: str,
    unit_ids: list[str],
    n_samples: int,
    seed: int,
    state_codes: list[str] | None = None,
    rel_codes: list[str] | None = None,
) -> UncertaintyOutput:
    cfg = RuntimeConfig(
        mode="uncertainty",
        scenario_mode=scenario_mode,
        unit_ids=unit_ids,
        n_samples=n_samples,
        seed=seed,
        show_progress=True,
        state_intervention_codes=state_codes or [],
        relationship_intervention_codes=rel_codes or [],
    )
    return run_prediction(cfg)


def compute_quantiles_sem(
    output: UncertaintyOutput, unit_id: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Stack SEM trajectories and compute quantiles.

    Returns (q025, q50, q975) each shaped (n_vars, n_timesteps).
    """
    samples = output.results[unit_id].samples
    stack = np.asarray([s.sem_trajectory for s in samples], dtype=float)
    return np.quantile(stack, [0.025, 0.5, 0.975], axis=0)


def compute_quantiles_cdc(
    output: UncertaintyOutput, unit_id: str, metric: str
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Stack one CDC metric and compute quantiles.

    Returns (q025, q50, q975) each shaped (n_timesteps,).
    """
    samples = output.results[unit_id].samples
    stack = np.asarray(
        [getattr(s.cdc_output, metric) for s in samples], dtype=float
    )
    return np.quantile(stack, [0.025, 0.5, 0.975], axis=0)


def get_sem_years(output: UncertaintyOutput, unit_id: str) -> np.ndarray:
    """Reconstruct the SEM year axis from sem_pred_years + trajectory length."""
    bundle = StandardizedBundle(Path("standardized_input.npz"))
    sem_pred_years = bundle.sem_pred_years
    n_timesteps = output.results[unit_id].samples[0].sem_trajectory.shape[1]
    return extend_years(sem_pred_years, n_timesteps)


def build_result_json(
    baseline: UncertaintyOutput,
    intervention: UncertaintyOutput,
    scenario: ScenarioDef,
    unit_id: str,
    unit,
) -> dict:
    v_names = baseline.v_names
    sem_years = get_sem_years(baseline, unit_id)
    cdc_years = np.asarray(baseline.years, dtype=float)

    sem_forecast_start = float(max(unit.amis_years))
    cdc_forecast_start = float(max(unit.cdc_years))

    def quantile_dict(q025, q50, q975):
        return {
            "q025": np.asarray(q025, dtype=float).tolist(),
            "q50": np.asarray(q50, dtype=float).tolist(),
            "q975": np.asarray(q975, dtype=float).tolist(),
        }

    bl_sem = compute_quantiles_sem(baseline, unit_id)
    iv_sem = compute_quantiles_sem(intervention, unit_id)

    sem_data = {
        "variables": list(v_names),
        "labels": {v: SEM_LABELS.get(v, v) for v in v_names},
        "years": sem_years.tolist(),
        "forecast_start_year": sem_forecast_start,
        "baseline": {},
        "intervention": {},
        "observed": {},
    }

    for i, var in enumerate(v_names):
        sem_data["baseline"][var] = quantile_dict(bl_sem[0][i], bl_sem[1][i], bl_sem[2][i])
        sem_data["intervention"][var] = quantile_dict(iv_sem[0][i], iv_sem[1][i], iv_sem[2][i])

        if var in unit.amis_names:
            obs_vals = unit.get_amis(var)
            if obs_vals is not None:
                sem_data["observed"][var] = {
                    "years": np.asarray(unit.amis_years, dtype=float).tolist(),
                    "values": np.asarray(obs_vals, dtype=float).tolist(),
                }

    cdc_data = {
        "variables": list(CDC_METRICS),
        "labels": {m: CDC_LABELS[m] for m in CDC_METRICS},
        "years": cdc_years.tolist(),
        "forecast_start_year": cdc_forecast_start,
        "baseline": {},
        "intervention": {},
        "observed": {},
    }

    for metric in CDC_METRICS:
        bl_cdc = compute_quantiles_cdc(baseline, unit_id, metric)
        iv_cdc = compute_quantiles_cdc(intervention, unit_id, metric)
        cdc_data["baseline"][metric] = quantile_dict(*bl_cdc)
        cdc_data["intervention"][metric] = quantile_dict(*iv_cdc)

        raw_name = CDC_OUTPUT_TO_RAW.get(metric)
        if raw_name and raw_name in (unit.cdc_names or []):
            obs_vals = unit.get_cdc(raw_name)
            if obs_vals is not None and unit.cdc_years is not None:
                cdc_data["observed"][metric] = {
                    "years": np.asarray(unit.cdc_years, dtype=float).tolist(),
                    "values": np.asarray(obs_vals, dtype=float).tolist(),
                }

    return {
        "scenario_id": scenario.id,
        "state": unit_id,
        "sem": sem_data,
        "cdc": cdc_data,
    }


def build_scenarios_json(scenarios: list[ScenarioDef]) -> dict:
    return {
        "scenarios": [
            {
                "id": s.id,
                "label": s.label,
                "description": s.description,
                "state_interventions": s.state_interventions,
                "relationship_interventions": s.relationship_interventions,
            }
            for s in scenarios
        ]
    }


def build_metadata_json(
    v_names: list[str], cdc_years: np.ndarray, sem_years: np.ndarray, n_samples: int
) -> dict:
    return {
        "sem_variables": list(v_names),
        "sem_labels": {v: SEM_LABELS.get(v, v) for v in v_names},
        "cdc_variables": list(CDC_METRICS),
        "cdc_labels": dict(CDC_LABELS),
        "cdc_year_range": [int(cdc_years[0]), int(cdc_years[-1])],
        "sem_year_range": [int(sem_years[0]), int(sem_years[-1])],
        "n_samples": n_samples,
        "interventions": {
            "state": {
                code: {"label": v.get("label", code), "variable": v["var"], "delta": v["delta"]}
                for code, v in INTERVENTION_CODEBOOK.items()
            },
            "relationship": {
                code: {"from": v["from"], "to": v["to"], "delta": v["delta"]}
                for code, v in REL_CODEBOOK.items()
            },
        },
    }


def write_json(data: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"  wrote {path} ({path.stat().st_size:,} bytes)")


def main():
    parser = argparse.ArgumentParser(description="Export pipeline results to JSON")
    parser.add_argument("--units", nargs="+", default=["NY", "CA", "TX"])
    parser.add_argument("--n-samples", type=int, default=500)
    parser.add_argument("--seed", type=int, default=123)
    parser.add_argument("--out-dir", type=Path, default=Path("webapp/data"))
    parser.add_argument(
        "--scenarios",
        nargs="+",
        default=None,
        help="Scenario IDs to export (default: all)",
    )
    args = parser.parse_args()

    scenario_map = {s.id: s for s in SCENARIOS}
    selected = (
        [scenario_map[sid] for sid in args.scenarios if sid in scenario_map]
        if args.scenarios
        else SCENARIOS
    )

    if not selected:
        print(f"No valid scenarios. Available: {list(scenario_map.keys())}", file=sys.stderr)
        return 1

    bundle = StandardizedBundle(Path("standardized_input.npz"))
    units = bundle.build_units()
    available = set(units.keys())
    unit_ids = [u for u in args.units if u in available]
    missing = set(args.units) - available
    if missing:
        print(f"Warning: skipping unknown units: {missing}", file=sys.stderr)
    if not unit_ids:
        print("No valid units to export.", file=sys.stderr)
        return 1

    print(f"Running baseline ({len(unit_ids)} units, {args.n_samples} samples)...")
    baseline = run_scenario("baseline", unit_ids, args.n_samples, args.seed)

    baseline_scenario = ScenarioDef(
        id="baseline", label="Baseline", description="No intervention",
        state_interventions=[], relationship_interventions=[],
    )
    for uid in unit_ids:
        result = build_result_json(baseline, baseline, baseline_scenario, uid, units[uid])
        write_json(result, args.out_dir / "results" / "baseline" / f"{uid}.json")

    for scenario in selected:
        print(f"Running intervention '{scenario.id}'...")
        intervention = run_scenario(
            "intervention",
            unit_ids,
            args.n_samples,
            args.seed,
            state_codes=scenario.state_interventions,
            rel_codes=scenario.relationship_interventions,
        )

        for uid in unit_ids:
            result = build_result_json(baseline, intervention, scenario, uid, units[uid])
            write_json(result, args.out_dir / "results" / scenario.id / f"{uid}.json")

    sem_years = get_sem_years(baseline, unit_ids[0])
    cdc_years = np.asarray(baseline.years, dtype=float)

    write_json(build_scenarios_json(selected), args.out_dir / "scenarios.json")
    write_json({"states": sorted(unit_ids)}, args.out_dir / "states.json")
    write_json(
        build_metadata_json(baseline.v_names, cdc_years, sem_years, args.n_samples),
        args.out_dir / "metadata.json",
    )

    print(f"\nExport complete → {args.out_dir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
