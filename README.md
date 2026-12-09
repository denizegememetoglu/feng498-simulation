# FENG 498: Warehouse Layout Optimization via Discrete-Event Simulation

A SimPy discrete-event simulation of the kitting warehouse at the Schneider Electric Manisa medium-voltage switchgear plant, with a Three.js 3D viewer that replays the recorded runs. The model compares six storage assignment (slotting) policies, including the plant's actual SAP placement and a proposed line-aware policy, on kitting lead time, waiting time, reach-truck utilization, throughput and operator walking distance.

**Live demo:** [3D viewer and analytics dashboards](https://denizegememetoglu.github.io/feng498-simulation/sim_v2.html)

[![3D viewer replaying a simulated shift](docs/figures/viewer_screenshot.png)](https://denizegememetoglu.github.io/feng498-simulation/sim_v2.html)

The viewer is fully static. It plays back the committed timelines in `docs/timeline/` (one recorded replication per policy, the last of the 20) and reads the run outputs in `docs/data/`, so it works from a fresh clone or straight from GitHub Pages. An [earlier layout viewer](https://denizegememetoglu.github.io/feng498-simulation/) is kept at `docs/index.html`.

## Results

N = 20 replications of 5 simulated working days per policy, with common random numbers so every policy faces the same demand in each replication. Sorted by mean kitting lead time:

| Policy | Lead time (min) | Total wait (min) | Preparation (min) | Reach-truck util. | Throughput (orders/day) | Walk (m/order) |
|---|---:|---:|---:|---:|---:|---:|
| **Line-aware Slotting (proposed)** | **4.25 ± 0.24** | **2.34** | **1.91** | **1.2%** | 398.6 | **56.6** |
| Baseline (Actual SAP) | 14.46 ± 1.36 | 10.16 | 4.31 | 24.7% | 398.5 | 99.8 |
| Double ABC | 16.42 ± 1.64 | 11.82 | 4.61 | 26.3% | 398.2 | 114.8 |
| Baseline (Heuristic) | 17.13 ± 1.77 | 12.43 | 4.70 | 25.7% | 398.1 | 117.6 |
| Usage-based ABC | 17.20 ± 1.80 | 12.47 | 4.73 | 26.0% | 398.1 | 120.2 |
| Travel-distance Optimized | 20.44 ± 2.75 | 15.43 | 5.10 | 40.4% | 397.0 | 82.2 |

Lead time is mean ± 95% CI half-width. Throughput is set by the arrival stream, so it does not separate the policies. Source: `docs/data/policy_summary.json` and `docs/data/kpi_by_replication.csv`.

These figures come from a re-run made in December 2026, after submission, with three defects in the model fixed. The report PDFs describe the earlier run. See [Corrections after submission](#corrections-after-submission).

- **Line-aware slotting cuts lead time by 71%** against the actual SAP placement (10.2 min per order, 95% CI 9.0 to 11.4, paired t-test p = 3.7e-13). Walking falls by 43% and picking reach-truck utilization goes from 24.7% to 1.2%. It needs re-slotting only, no physical layout change.
- **Lead time follows preparation time.** Most of the lead time is the wait for a free operator (10.2 of 14.5 min under the SAP placement), while the wait for a reach truck stays under 0.1 min in every policy. Kit orders arrive in bursts, so the longer one kit takes to prepare, the longer the rest of the burst queues: across the six policies mean lead time and mean preparation time correlate at r = 0.99. Preparation is slow when the operator walks far or has to stand by while a reach truck drives over and brings a pallet down. The travel-distance policy walks 18% less than the SAP placement and still comes last, because it fills the slots nearest the kitting area whatever their level, so the most-picked materials end up where a truck is needed (40% utilization).
- **The gap widens under load.** In a 2x arrival-rate stress test (`scripts/stress_test.py`, 3 seeds x 3 days) the SAP placement degrades to 35.6 min lead time while line-aware holds at 5.9 min.
- Randomized-block ANOVA across the six policies, with the replication as block: lead time F(5, 95) = 173.2 (p = 4.0e-46). In paired tests with Holm adjustment every pair of policies differs on lead time except the heuristic baseline and Usage-based ABC.

![Policy comparison](docs/figures/policy_comparison.png)

## Reports

- [Final report](report/FENG498_Final_Report.pdf) (33 pages)
- [IEEE-format paper](report/FENG498_Final_Report_IEEE.pdf) (16 pages)
- [Poster](report/FENG498_Poster.pdf)

All three were written before the corrections below and state the figures of the earlier run.

## Corrections after submission

A code review in December 2026, six months after submission, found three defects in the model and two in the statistics. They are fixed here, and the main run, the sensitivity sweep, the stress test and the validation were repeated with the same inputs and seeds.

1. **The proposed policy did not use the production lines.** It looked up a material's line through the SAP MRP-controller descriptions, which never match the line names in the layout, so every material was slotted around the central kitting point. The line now comes from the dispatch records, as the line that orders the material most often. 1,134 picked rack materials are slotted from their own line's kitting point and 530 from the central point, because the layout has a kitting point for only four of the lines (F400, MCSET, PREMSET and SM6-36).
2. **The travel-distance policy ranked materials by the wrong quantity.** A material missing from the dispatch records was ranked by its consumption in units instead of by zero picks, which put never-picked materials into the nearest slots. The ranking is now by pick count.
3. **Rack faces were ignored.** Every rack position could be reached from both of its faces and the nearer one won, whatever side the layout declares as its kitting corridor or truck aisle. Operators and trucks now use the declared side.
4. **Statistics.** The policies were compared with one-way ANOVA, Tukey and Welch tests, which treat the 20 replications of each policy as independent samples although the design pairs them. The analysis now adds a randomized-block ANOVA and paired tests for every pair of policies with Holm adjustment. It also counted higher reach-truck and operator utilization as better. Lower is now better.

| | As submitted | Corrected |
|---|---:|---:|
| Line-aware lead time (min) | 6.91 | 4.25 |
| Actual SAP lead time (min) | 12.37 | 14.46 |
| Lead-time reduction | 44% | 71% |
| Line-aware walk (m/order) | 92.4 | 56.6 |
| Actual SAP walk (m/order) | 89.0 | 99.8 |
| Travel-distance lead time (min) | 24.60 | 20.44 |
| Stress test lead time, SAP / line-aware (min) | 34.1 / 13.5 | 35.6 / 5.9 |

Line-aware is still the best policy and travel-distance the worst. Double ABC and the heuristic baseline swap places in between. The improvement over the SAP placement is larger than reported because the proposed policy now does what its description says. The lead time of the SAP baseline rose because its picks now go to the declared rack face, which lengthens the walks.

## How it works

- **Demand**: kit orders arrive in batches whose sizes and gaps are sampled from empirical distributions fitted to four months of SAP dispatch records (18,164 timestamped orders in 3,885 batches). Simulated arrivals average 400.5 orders/day, within 1.1% of the recorded 396.2.
- **Warehouse**: 11 rack rows with 3,101 modelled pallet positions, 4 Kardex units, 7 reach trucks and 8 operators. The lower rack levels are hand-reachable, higher levels need a reach truck. Pick times come from a video time-motion study.
- **Policies**: six slotting policies in `src/slotting.py`. The proposed one takes the materials in order of pick frequency and gives each the nearest free hand-reachable position to the kitting point of the production line that orders it most. Materials of lines without a kitting point in the layout are placed around the central kitting point.
- **Statistics** (`src/analyze.py`): randomized-block ANOVA with the replication as block, and paired-by-replication t-tests for every pair of policies with Holm adjustment, on N = 20 replications (seeds 42 to 61). Policies share one arrival random stream per replication (mean between-policy lead-time correlation 0.83). One-way ANOVA, Tukey HSD and Welch tests are still in the output for comparison.
- **Validation** (`src/validate.py`): chi-square and paired t-tests of simulated against recorded pick distributions, a daily volume calibration gate and route checks. The volume gate passes. The chi-square test rejects equality of the simulated and recorded pick distributions across racks (pooled χ²(7) = 535.05, Cramér's V = 0.22, a small effect), so the overall status is a warning, as disclosed in the report.
- **Sensitivity** (`src/sensitivity.py`): one-at-a-time ±20% sweeps of nine parameters on the heuristic baseline. Lead time is most sensitive to the arrival rate (40.7% swing), operator walking speed (39.4%) and the reach-truck lift time per level (19.1%).

Modelling assumptions are documented in [ASSUMPTIONS.md](ASSUMPTIONS.md).

## Limitations

- The model simulates picking only. Forward-slot replenishment is out of scope for all policies, so the reach-truck figures are picking workload, not total fleet workload.
- Slotting is optimized on the same demand history it is evaluated on, so the improvement is an upper bound.
- The validation tests use the dispatch window the arrival model was fitted on. They are internal-consistency checks, not holdout validation.
- Orders still in the system when a replication ends are left out of the means. Over the 20 replications that is 33 kits for line-aware, 297 for the SAP baseline and 499 for travel-distance, out of 40,052 started, so the lead times of the slower policies are biased downwards.
- The SAP bin codes do not record the rack level. The Actual SAP baseline puts each material at the lowest free level of its recorded bay, which favours the baseline. Only 750 materials have a decodable rack bin. 2,872 are Kardex materials and the remaining 2,319 are placed by the heuristic rule.
- The heuristic baseline, the two ABC policies and the fallback part of the SAP baseline draw from level pools that leave out 234 hand-reachable positions on the truck-aisle side of racks H, I, J and U. The line-aware policy uses them, so part of its advantage is access to more easy positions.
- Reach trucks are routed like operators and may drive through the narrow kitting corridors, so truck travel is somewhat optimistic.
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

The raw partner data is not in the repository, so the full pipeline (`python -m src.zwm92`, `src.main`, `src.analyze`, `src.validate`, `src.sensitivity`) cannot be re-run from a clone. The committed outputs under `docs/data/` and `docs/timeline/` are the corrected run. `docs/data/run_manifest.json` records the commit and the input hashes it was made from.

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

Raw SAP exports, the time-study workbook, CAD drawings and site photographs belong to the industry partner and are not included. Only simulation outputs, the modelled rack geometry and generated figures are committed. The published playback timelines leave out the partner's material numbers, and no published file lists which material sits in which bin.

## Credits

FENG 498 senior project, Department of Industrial Engineering, Izmir University of Economics, 2026.

Team: Deniz Etensel, Deniz Ege Memetoğlu, Nehir Konyar, Elif Bostancı, Yiğit Kaçar, Sümeyra Pulça. Supervisor: Dr. Oktay Karabağ. Simulation and viewer code by Deniz Ege Memetoğlu.

Finished coursework, archived and not maintained.
