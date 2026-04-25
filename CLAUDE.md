# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

Inference-only runtime for the EEE System Dynamics prediction model, producing forward projections of socio-behavioral (SEM) and epidemiological (CDC/Epi) variables for MSM populations by geography. Designed for integration into the StigmaScope dashboard for the Ending the HIV Epidemic initiative.

## Setup and Commands

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run deterministic baseline:
```bash
python -m cli --mode deterministic --scenario-mode baseline --units NY
```

Run with intervention:
```bash
python -m cli --mode deterministic --scenario-mode intervention --units NY \
  --state-codes reduce_ahs --relationship-codes weaken_stigma_to_hivtest
```

Run uncertainty (Monte Carlo):
```bash
python -m cli --mode uncertainty --scenario-mode baseline --units NY --n-samples 500 --seed 123
```

Generate plots:
```bash
python -m cli --mode deterministic --scenario-mode baseline --units NY --plot --plot-dir plots
```

There are no tests or linter configured in this repo.

## Architecture

The runtime is a pipeline: **Input → Prediction → Output**.

### Input Layer
All data comes from a single `standardized_input.npz` file containing SEM observations, SEM posterior parameter samples, CDC raw series, and CDC posterior parameter samples, indexed by geography. `input/standardized_runtime.py` defines `StandardizedBundle` which lazily loads and caches the `.npz`, and two loader classes (`StandardizedSEMParamsLoader`, `StandardizedCDCParamsLoader`) that provide point estimates or posterior samples by geography. `input/loaders.py` wires these together based on `RuntimeConfig`.

### Prediction Layer — Two Coupled Models
The core of the system is a **joint SEM + Epi model** coupled through shared variables:

1. **SEM predictor** (`prediction/sem_predictor.py`): Rolls out a discrete-time linear dynamical system `X(t+1) = J * X(t) + u` in logit space, then inverse-logits to get proportions. The `J` matrix encodes inter-variable relationships (e.g., stigma → testing). Interventions modify either the state vector (`StateIntervention`) or the `J` matrix itself (`RelationshipIntervention`) at each timestep.

2. **Epi predictor** (`prediction/epi_predictor.py`): Takes SEM-derived inputs (testing hazard, PrEP use, risk behavior) plus CDC-specific parameters (beta, alpha, kdx, U0, kappa_prep) and simulates an undiagnosed/diagnosed compartment model forward in time.

3. **Coupling** (`alignment.py`): `build_cdc_inputs_from_sem()` bridges the two models — it extracts SEM trajectory variables, aligns them to CDC model years via interpolation, and derives epi inputs (e.g., `hazard_proxy` converts testing probability to a hazard rate).

`prediction/joint.py` contains `JointRunner` (deterministic) and `UncertaintyRunner` (Monte Carlo over posterior samples of both SEM J-matrices and CDC parameters).

### Intervention System
Interventions are defined in `prediction/codebooks.py` as two dictionaries:
- `INTERVENTION_CODEBOOK`: state-level shifts (add delta to a variable in logit or probability space)
- `REL_CODEBOOK`: relationship-level shifts (modify entries in the J coupling matrix)

`prediction/intervention.py` builds intervention objects from codes, anchoring start time to the last observed year for each geography. Interventions ramp in over `duration_steps` using linear/step/sigmoid scaling.

### Key Data Types
- `Unit` (`data/unit.py`): A geography with AMIS (SEM) and CDC observed data
- `CDCParams` / `SEMParams` (`data/`): Per-geography model parameters
- `JointOutput` / `UncertaintyOutput` (`output/types.py`): Runtime results containing per-unit SEM trajectories and CDC outputs

### Coordinate Spaces
SEM prediction operates in **logit space** (`Transforms.logit` / `inverse_logit`). All SEM variables are proportions in [0,1]; the J-matrix dynamics happen in logit space and results are transformed back. The CDC epi model operates in **count space**.
