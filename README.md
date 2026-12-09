# FENG 498: Warehouse Layout Optimization via Discrete-Event Simulation

A SimPy discrete-event simulation of the kitting warehouse at the Schneider Electric Manisa medium-voltage switchgear plant, with a Three.js 3D viewer that replays the recorded runs. The model compares six storage assignment (slotting) policies, including the plant's actual SAP placement and a proposed line-aware policy, on kitting lead time, waiting time, reach-truck utilization, throughput and operator walking distance.

**Live demo:** [3D viewer and analytics dashboards](https://denizegememetoglu.github.io/feng498-simulation/sim_v2.html)

[![3D viewer replaying a simulated shift](docs/figures/viewer_screenshot.png)](https://denizegememetoglu.github.io/feng498-simulation/sim_v2.html)

The viewer is fully static. It plays back the committed timelines in `docs/timeline/` (one recorded replication per policy, the last of the 20) and reads the run outputs in `docs/data/`, so it works from a fresh clone or straight from GitHub Pages. An [earlier layout viewer](https://denizegememetoglu.github.io/feng498-simulation/) is kept at `docs/index.html`.

## Results

N = 20 replications of 5 simulated working days per policy, with common random numbers so every policy faces the same demand in each replication. Sorted by mean kitting lead time:

| Policy | Lead time (min) | Total wait (min) | Reach-truck util. | Throughput (orders/day) | Walk (m/order) |
|---|---:|---:|---:|---:|---:|
| **Line-aware Slotting (proposed)** | **6.91 ± 0.47** | **4.26** | **1.3%** | 398.6 | 92.4 |
| Baseline (Actual SAP) | 12.37 ± 1.07 | 8.45 | 21.7% | 398.5 | **89.0** |
| Baseline (Heuristic) | 14.71 ± 1.33 | 10.40 | 22.8% | 398.4 | 106.1 |
| Double ABC | 14.74 ± 1.35 | 10.40 | 24.6% | 398.4 | 104.6 |
| Usage-based ABC | 15.24 ± 1.44 | 10.82 | 24.4% | 398.4 | 108.8 |
| Travel-distance Optimized | 24.60 ± 3.36 | 19.03 | 44.0% | 396.2 | 96.1 |

Lead time is mean ± 95% CI half-width. Source: `docs/data/policy_summary.json` and `docs/data/kpi_by_replication.csv`.

- **Line-aware slotting cuts lead time by 44%** against the actual SAP placement (5.46 min per order, paired t-test p = 3.7e-13) and takes picking reach-truck utilization from 21.7% to 1.3%, for 3.4 m more walking per order. It needs re-slotting only, no physical layout change.
- **Queueing drives lead time, not distance.** Across the six policies, reach-truck utilization and mean lead time correlate at r = 0.98. The travel-distance policy performs worst because it concentrates fast movers on levels that need a reach truck: utilization rises to 44% and 607 kits are still in flight at cut-off over the 20 replications, against 250 for the SAP baseline and 91 for line-aware.
- **The gap widens under load.** In a 2x arrival-rate stress test (`scripts/stress_test.py`, 3 seeds x 3 days) the SAP placement degrades to 34.1 min lead time while line-aware holds at 13.5 min.
- One-way ANOVA across the six policies: lead time F = 47.1 (p = 3.5e-26), total wait F = 33.1, reach-truck utilization F = 430.1.

![Policy comparison](docs/figures/policy_comparison.png)

## Reports

- [Final report](report/FENG498_Final_Report.pdf) (33 pages)
- [IEEE-format paper](report/FENG498_Final_Report_IEEE.pdf) (16 pages)
- [Poster](report/FENG498_Poster.pdf)

## How it works

- **Demand**: kit orders arrive in batches whose sizes and gaps are sampled from empirical distributions fitted to four months of SAP dispatch records (18,164 timestamped orders in 3,885 batches). Simulated arrivals average 400.5 orders/day, within 1.1% of the recorded 396.2.
- **Warehouse**: 11 rack rows with 3,101 modelled pallet positions, 4 Kardex units, 7 reach trucks and 8 operators. The lower rack levels are hand-reachable, higher levels need a reach truck. Pick times come from a video time-motion study.
- **Policies**: six slotting policies in `src/slotting.py`. The proposed one places each production line's frequent materials at hand-reachable levels next to that line's kitting corridor.
- **Statistics** (`src/analyze.py`): ANOVA, Tukey HSD, Welch and paired-by-replication t-tests on N = 20 replications (seeds 42 to 61). Policies share one arrival random stream per replication (mean between-policy lead-time correlation 0.90).
- **Validation** (`src/validate.py`): chi-square and paired t-tests of simulated against recorded pick distributions, a daily volume calibration gate and route checks. The volume gate passes. The chi-square test rejects equality of the simulated and recorded pick distributions across racks (pooled χ²(7) = 535.05, Cramér's V = 0.22, a small effect), so the overall status is a warning, as disclosed in the report.
- **Sensitivity** (`src/sensitivity.py`): one-at-a-time ±20% sweeps of nine parameters. Lead time is most sensitive to operator walking speed (38.3% swing), the arrival rate (37.4%) and the reach-truck lift time per level (18.5%).

Modelling assumptions are documented in [ASSUMPTIONS.md](ASSUMPTIONS.md).

## Limitations

- The model simulates picking only. Forward-slot replenishment is out of scope for all policies, so the reach-truck figures are picking workload, not total fleet workload.
- Slotting is optimized on the same demand history it is evaluated on, so the improvement is an upper bound.
- The validation tests use the dispatch window the arrival model was fitted on. They are internal-consistency checks, not holdout validation.
- The rack layout and the 3D scene were modelled by hand from the floor plan and rack drawings, not extracted from CAD. They are two separate models tied together by a fixed transform: measured against the rack drawing, the simulation layout is about 10% longer across the rack rows and 1% shorter along them, and the scene draws rack B one bay shorter than the simulation models it.

## Running it

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-vv.txt

# viewer
python -m http.server 8000      # then open http://localhost:8000/docs/sim_v2.html

# tests (the three that need the raw partner data are skipped)
.venv/bin/python -m pytest tests/ -q
```

The raw partner data is not in the repository, so the full pipeline (`python -m src.zwm92`, `src.main`, `src.analyze`, `src.validate`, `src.sensitivity`) cannot be re-run from a clone. The committed outputs under `docs/data/` and `docs/timeline/` are the final run.

## Repository layout

```text
src/          simulation core: SimPy processes, slotting policies, KPIs, statistics, validation
scripts/      V&V suite, sanity checks, stress test, layout and assignment exporters
docs/         GitHub Pages root: viewers, run outputs (data/), playback timelines (timeline/), figures/
config/       modelled rack geometry and rack mapping
report/       final report, IEEE-format paper, poster
tests/        pytest suite
```

## Data and confidentiality

Raw SAP exports, the time-study workbook, CAD drawings and site photographs belong to the industry partner and are not included. Only simulation outputs, the modelled rack geometry and generated figures are committed.

## Credits

FENG 498 senior project, Department of Industrial Engineering, Izmir University of Economics, 2026.

Team: Deniz Etensel, Deniz Ege Memetoğlu, Nehir Konyar, Elif Bostancı, Yiğit Kaçar, Sümeyra Pulça. Supervisor: Dr. Oktay Karabağ. Simulation and viewer code by Deniz Ege Memetoğlu.

Finished coursework, archived and not maintained.
