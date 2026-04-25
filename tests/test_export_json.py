"""Tests for export_json.py — quantile computation, year axes, JSON shape."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from alignment import extend_years
from export_json import (
    CDC_LABELS,
    CDC_METRICS,
    CDC_OUTPUT_TO_RAW,
    SEM_LABELS,
    build_metadata_json,
    build_result_json,
    build_scenarios_json,
    compute_quantiles_cdc,
    compute_quantiles_sem,
    get_sem_years,
    ScenarioDef,
)
from output.types import CDCOutput, UncertaintyOutput, UncertaintyResult, UncertaintySample


def _make_samples(n_samples: int, n_vars: int, n_sem_t: int, n_cdc_t: int):
    """Build synthetic UncertaintySamples with deterministic data."""
    rng = np.random.default_rng(42)
    samples = []
    for i in range(n_samples):
        sem_traj = rng.random((n_vars, n_sem_t))
        cdc_out = CDCOutput(
            unit_id="TEST",
            years=np.arange(2017, 2017 + n_cdc_t),
            diagnosed=rng.random(n_cdc_t) * 1000,
            incidence=rng.random(n_cdc_t) * 500,
            prep_on_count=rng.random(n_cdc_t) * 200,
            undiagnosed=rng.random(n_cdc_t) * 100,
        )
        samples.append(UncertaintySample(
            sem_idx=i, cdc_idx=i, sem_trajectory=sem_traj, cdc_output=cdc_out,
        ))
    return samples


def _make_output(n_samples=50, n_vars=8, n_sem_t=10, n_cdc_t=20):
    v_names = [
        "stigma_ahs", "stigma_gss", "stigma_family", "out_gid",
        "seehcp", "risk_behavior", "prep_used", "hivtest12",
    ][:n_vars]
    samples = _make_samples(n_samples, n_vars, n_sem_t, n_cdc_t)
    years = np.arange(2017, 2017 + n_cdc_t)
    result = UncertaintyResult(unit_id="TEST", samples=samples, years=years)
    return UncertaintyOutput(results={"TEST": result}, years=years, v_names=v_names)


class TestQuantileComputation:
    def test_sem_quantiles_shape(self):
        out = _make_output(n_samples=100, n_vars=8, n_sem_t=10)
        q025, q50, q975 = compute_quantiles_sem(out, "TEST")
        assert q025.shape == (8, 10)
        assert q50.shape == (8, 10)
        assert q975.shape == (8, 10)

    def test_sem_quantiles_ordering(self):
        out = _make_output(n_samples=100)
        q025, q50, q975 = compute_quantiles_sem(out, "TEST")
        assert np.all(q025 <= q50)
        assert np.all(q50 <= q975)

    def test_sem_quantiles_match_numpy(self):
        out = _make_output(n_samples=100, n_vars=4, n_sem_t=5)
        stack = np.asarray([s.sem_trajectory for s in out.results["TEST"].samples])
        expected = np.quantile(stack, [0.025, 0.5, 0.975], axis=0)
        q025, q50, q975 = compute_quantiles_sem(out, "TEST")
        np.testing.assert_array_equal(q025, expected[0])
        np.testing.assert_array_equal(q50, expected[1])
        np.testing.assert_array_equal(q975, expected[2])

    def test_cdc_quantiles_shape(self):
        out = _make_output(n_samples=100, n_cdc_t=20)
        for metric in CDC_METRICS:
            q025, q50, q975 = compute_quantiles_cdc(out, "TEST", metric)
            assert q025.shape == (20,)
            assert q50.shape == (20,)
            assert q975.shape == (20,)

    def test_cdc_quantiles_ordering(self):
        out = _make_output(n_samples=100)
        for metric in CDC_METRICS:
            q025, q50, q975 = compute_quantiles_cdc(out, "TEST", metric)
            assert np.all(q025 <= q50)
            assert np.all(q50 <= q975)

    def test_cdc_quantiles_match_numpy(self):
        out = _make_output(n_samples=100, n_cdc_t=15)
        stack = np.asarray([s.cdc_output.diagnosed for s in out.results["TEST"].samples])
        expected = np.quantile(stack, [0.025, 0.5, 0.975], axis=0)
        q025, q50, q975 = compute_quantiles_cdc(out, "TEST", "diagnosed")
        np.testing.assert_array_equal(q025, expected[0])
        np.testing.assert_array_equal(q50, expected[1])
        np.testing.assert_array_equal(q975, expected[2])


class TestSEMYearReconstruction:
    def test_extend_years_basic(self):
        sem_pred = np.array([2018, 2020, 2022, 2024])
        extended = extend_years(sem_pred, 10)
        expected = np.array([2018, 2020, 2022, 2024, 2026, 2028, 2030, 2032, 2034, 2036])
        np.testing.assert_array_equal(extended, expected)

    def test_extend_years_no_extension(self):
        sem_pred = np.array([2018, 2020, 2022, 2024])
        extended = extend_years(sem_pred, 4)
        np.testing.assert_array_equal(extended, sem_pred)

    def test_extend_years_truncation(self):
        sem_pred = np.array([2018, 2020, 2022, 2024])
        extended = extend_years(sem_pred, 3)
        np.testing.assert_array_equal(extended, np.array([2018, 2020, 2022]))

    def test_get_sem_years_matches_trajectory(self):
        out = _make_output(n_sem_t=10)
        with patch("export_json.StandardizedBundle") as MockBundle:
            mock_bundle = MockBundle.return_value
            mock_bundle.sem_pred_years = np.array([2018, 2020, 2022, 2024])
            years = get_sem_years(out, "TEST")
        assert len(years) == 10
        assert years[0] == 2018
        assert years[-1] == 2036


class TestJSONShape:
    @pytest.fixture
    def result_json(self):
        out = _make_output(n_samples=20, n_vars=8, n_sem_t=10, n_cdc_t=20)
        scenario = ScenarioDef(
            id="test_scenario",
            label="Test",
            description="Test scenario",
            state_interventions=["reduce_ahs"],
            relationship_interventions=[],
        )
        unit = SimpleNamespace(
            id="TEST",
            amis_years=np.array([2018.0, 2020.0, 2022.0, 2024.0]),
            amis_values=np.random.default_rng(1).random((8, 4)),
            amis_names=out.v_names,
            cdc_years=np.array([2017.0, 2018.0, 2019.0, 2020.0, 2021.0, 2022.0]),
            cdc_values=np.random.default_rng(2).random((6, 6)),
            cdc_names=["PrEP Eligible", "Estimated HIV prevalence (MSM)",
                        "HIV viral suppression", "Estimated HIV incidence (MSM)",
                        "HIV diagnoses", "PrEP"],
            get_amis=lambda name, _v=out.v_names, _vals=None: (
                np.random.default_rng(1).random((8, 4))[_v.index(name)]
                if name in _v else None
            ),
            get_cdc=lambda name, _names=["PrEP Eligible", "Estimated HIV prevalence (MSM)",
                                          "HIV viral suppression", "Estimated HIV incidence (MSM)",
                                          "HIV diagnoses", "PrEP"],
                                   _vals=np.random.default_rng(2).random((6, 6)):
                _vals[_names.index(name)] if name in _names else None,
        )
        with patch("export_json.StandardizedBundle") as MockBundle:
            mock_bundle = MockBundle.return_value
            mock_bundle.sem_pred_years = np.array([2018, 2020, 2022, 2024])
            return build_result_json(out, out, scenario, "TEST", unit)

    def test_top_level_keys(self, result_json):
        assert set(result_json.keys()) == {"scenario_id", "state", "sem", "cdc"}

    def test_sem_section_keys(self, result_json):
        sem = result_json["sem"]
        assert set(sem.keys()) == {
            "variables", "labels", "years", "forecast_start_year",
            "baseline", "intervention", "observed",
        }

    def test_cdc_section_keys(self, result_json):
        cdc = result_json["cdc"]
        assert set(cdc.keys()) == {
            "variables", "labels", "years", "forecast_start_year",
            "baseline", "intervention", "observed",
        }

    def test_sem_variables_count(self, result_json):
        assert len(result_json["sem"]["variables"]) == 8
        assert len(result_json["sem"]["baseline"]) == 8
        assert len(result_json["sem"]["intervention"]) == 8

    def test_cdc_variables_count(self, result_json):
        assert result_json["cdc"]["variables"] == ["diagnosed", "incidence", "prep_on_count"]
        assert len(result_json["cdc"]["baseline"]) == 3

    def test_quantile_arrays_length(self, result_json):
        n_sem_t = len(result_json["sem"]["years"])
        n_cdc_t = len(result_json["cdc"]["years"])
        for var in result_json["sem"]["variables"]:
            for q in ["q025", "q50", "q975"]:
                assert len(result_json["sem"]["baseline"][var][q]) == n_sem_t
                assert len(result_json["sem"]["intervention"][var][q]) == n_sem_t
        for metric in result_json["cdc"]["variables"]:
            for q in ["q025", "q50", "q975"]:
                assert len(result_json["cdc"]["baseline"][metric][q]) == n_cdc_t

    def test_observed_data_present(self, result_json):
        assert len(result_json["sem"]["observed"]) > 0
        for var, obs in result_json["sem"]["observed"].items():
            assert "years" in obs
            assert "values" in obs
            assert len(obs["years"]) == len(obs["values"])

    def test_json_serializable(self, result_json):
        serialized = json.dumps(result_json)
        roundtripped = json.loads(serialized)
        assert roundtripped["scenario_id"] == result_json["scenario_id"]


class TestCDCVariableMapping:
    def test_all_cdc_metrics_have_raw_mapping(self):
        for metric in CDC_METRICS:
            assert metric in CDC_OUTPUT_TO_RAW

    def test_raw_names_are_valid(self):
        known_cdc_raw = [
            "PrEP Eligible", "Estimated HIV prevalence (MSM)",
            "HIV viral suppression", "Estimated HIV incidence (MSM)",
            "HIV diagnoses", "PrEP",
        ]
        for raw_name in CDC_OUTPUT_TO_RAW.values():
            assert raw_name in known_cdc_raw

    def test_labels_cover_all_metrics(self):
        for metric in CDC_METRICS:
            assert metric in CDC_LABELS


class TestScenariosJSON:
    def test_scenarios_shape(self):
        scenarios = [
            ScenarioDef("s1", "Scenario 1", "desc", ["reduce_ahs"], []),
            ScenarioDef("s2", "Scenario 2", "desc", [], ["weaken_stigma_to_hivtest"]),
        ]
        result = build_scenarios_json(scenarios)
        assert "scenarios" in result
        assert len(result["scenarios"]) == 2
        assert result["scenarios"][0]["id"] == "s1"
        assert result["scenarios"][1]["relationship_interventions"] == ["weaken_stigma_to_hivtest"]


class TestMetadataJSON:
    def test_metadata_shape(self):
        v_names = ["stigma_ahs", "stigma_gss"]
        cdc_years = np.array([2017, 2018, 2019, 2020])
        sem_years = np.array([2018, 2020, 2022, 2024])
        result = build_metadata_json(v_names, cdc_years, sem_years, 500)
        assert result["sem_variables"] == ["stigma_ahs", "stigma_gss"]
        assert result["cdc_variables"] == CDC_METRICS
        assert result["n_samples"] == 500
        assert result["cdc_year_range"] == [2017, 2020]
        assert result["sem_year_range"] == [2018, 2024]
        assert "state" in result["interventions"]
        assert "relationship" in result["interventions"]


class TestIntegration:
    """Integration test: run a tiny export and validate the output files."""

    @pytest.fixture
    def export_dir(self, tmp_path):
        from export_json import main
        import sys

        orig_argv = sys.argv
        sys.argv = [
            "export_json.py",
            "--units", "NY",
            "--n-samples", "10",
            "--seed", "42",
            "--out-dir", str(tmp_path / "data"),
            "--scenarios", "reduce_ahs",
        ]
        try:
            main()
        finally:
            sys.argv = orig_argv
        return tmp_path / "data"

    def test_files_created(self, export_dir):
        assert (export_dir / "scenarios.json").exists()
        assert (export_dir / "states.json").exists()
        assert (export_dir / "metadata.json").exists()
        assert (export_dir / "results" / "reduce_ahs" / "NY.json").exists()
        assert (export_dir / "results" / "baseline" / "NY.json").exists()

    def test_result_json_valid(self, export_dir):
        with open(export_dir / "results" / "reduce_ahs" / "NY.json") as f:
            d = json.load(f)
        assert d["scenario_id"] == "reduce_ahs"
        assert d["state"] == "NY"
        assert len(d["sem"]["variables"]) == 8
        assert len(d["cdc"]["variables"]) == 3
        for var in d["sem"]["variables"]:
            assert var in d["sem"]["baseline"]
            assert var in d["sem"]["intervention"]
            for q in ["q025", "q50", "q975"]:
                assert len(d["sem"]["baseline"][var][q]) == len(d["sem"]["years"])

    def test_baseline_vs_intervention_differ(self, export_dir):
        with open(export_dir / "results" / "reduce_ahs" / "NY.json") as f:
            d = json.load(f)
        bl = d["sem"]["baseline"]["stigma_ahs"]["q50"]
        iv = d["sem"]["intervention"]["stigma_ahs"]["q50"]
        assert bl != iv, "Intervention should change stigma_ahs trajectory"

    def test_states_json(self, export_dir):
        with open(export_dir / "states.json") as f:
            d = json.load(f)
        assert d["states"] == ["NY"]

    def test_observed_values_are_real(self, export_dir):
        with open(export_dir / "results" / "reduce_ahs" / "NY.json") as f:
            d = json.load(f)
        obs = d["sem"]["observed"]["stigma_ahs"]
        assert len(obs["years"]) == 4
        assert all(2018 <= y <= 2024 for y in obs["years"])
        assert all(0 < v < 1 for v in obs["values"])
