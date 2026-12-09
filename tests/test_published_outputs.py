"""Consistency checks on what the repository publishes.

None of these need partner data. They compare the committed run outputs, the
layout files and the viewer against each other, so a stale mirror or a viewer
constant that drifted away from the simulation fails here.
"""

import csv
import hashlib
import importlib.util
import json
import os
import re
from collections import Counter

import pytest

from src import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
DATA = os.path.join(DOCS, "data")

# policy name -> (timeline file key, per-policy CSV prefix)
POLICIES = {
    "Baseline (Heuristic)": ("baseline_heuristic", "baseline_heuristic"),
    "Baseline (Actual SAP)": ("baseline_actual_sap", None),  # per-policy CSVs withdrawn
    "Usage-based ABC": ("usage_based_abc", "usage-based_abc"),
    "Double ABC": ("double_abc", "double_abc"),
    "Travel-distance Optimized": ("travel_distance_optimized", "travel-distance_optimized"),
    "Line-aware Slotting": ("line_aware_slotting", "line-aware_slotting"),
}


def _json(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


def _text(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def _sha256(*parts):
    with open(os.path.join(ROOT, *parts), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _viewer_affine():
    """(AX, BX, CY, DY) as hard-coded in the viewer."""
    m = re.search(
        r"SIM_FROM_CAD = \{AX: ([-\d.]+), BX: ([-\d.]+), CY: ([-\d.]+), DY: ([-\d.]+)\}",
        _text("docs", "sim_v2.html"),
    )
    assert m, "SIM_FROM_CAD not found in docs/sim_v2.html"
    return tuple(float(g) for g in m.groups())


# ── layout ──────────────────────────────────────────────────────────────────

def test_viewer_layout_copy_is_the_simulation_layout():
    assert _sha256("docs", "layout.json") == _sha256("config", "layout.json")


def test_results_were_produced_with_the_committed_layout():
    hashes = _json("docs", "data", "run_manifest.json")["file_hashes"]
    for path in ("config/layout.json", "config/rack_mapping_dwg_to_sap.json"):
        assert _sha256(*path.split("/")) == hashes[path], path


def _script(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts", f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_layout_files_are_built_from_the_drawing_geometry():
    """config/layout.json, its copy in docs/ and the viewer scene are exactly
    what scripts/build_layout.py makes of config/dwg_geometry.json."""
    for path, text in _script("build_layout").outputs().items():
        with open(path, encoding="utf-8") as f:
            assert f.read() == text, os.path.relpath(path, ROOT)


def test_viewer_constants_match_the_simulation():
    bl = _script("build_layout")
    assert _viewer_affine() == (bl.AX, bl.BX, bl.CY, bl.DY)

    m = re.search(r"SIM_RT_DEPOT = \[([-\d.]+), ([-\d.]+)\]", _text("docs", "sim_v2.html"))
    assert m, "SIM_RT_DEPOT not found in docs/sim_v2.html"
    assert (float(m.group(1)), float(m.group(2))) == (
        config.REACH_TRUCK_DEPOT_X, config.REACH_TRUCK_DEPOT_Y)


def test_every_simulated_bay_sits_on_a_drawn_bay():
    """Map each simulated bay centre into the viewer's frame (drawing cm).

    It must sit on the centre line of a drawn rack of the same letter, in the
    middle of one of its bays, and no two simulated bays may share a drawn bay.
    The one exception is the drawn bay over the pedestrian portal at the north
    end of rack U, which holds U1 (over the portal) and U2 (the rest of it).
    """
    ax, bx, cy, dy = _viewer_affine()
    rows = {}
    for r in _json("docs", "viewer_layout_v1.json")["racks"]:
        rows.setdefault(r["letter"], []).append(r)

    def drawn_bay(letter, sim_x, sim_y):
        px, py = (sim_y - dy) / cy, (sim_x - bx) / ax
        for row in rows[letter]:
            if row["dir"] == "x":
                along, across, centre = px, py, (row["y0"] + row["y1"]) / 2
            else:
                along, across, centre = py, px, (row["x0"] + row["x1"]) / 2
            if abs(across - centre) > 1.0:
                continue
            posts = sorted(row["posts"])
            for a, b in zip(posts, posts[1:]):
                if a < along < b:
                    return (row["drawing_id"], a, b), along - (a + b) / 2
        return None, None

    used = Counter()
    for rack in _json("config", "layout.json")["racks"]:
        for seg in rack["segments"]:
            assert len(seg["bay_centers"]) == seg["bays"]
            for i, (sim_x, sim_y) in enumerate(seg["bay_centers"]):
                code = f"{rack['id']}{seg['bay_code_start'] + i}"
                bay, off_middle = drawn_bay(rack["id"], sim_x, sim_y)
                assert bay, code
                used[bay] += 1
                if code not in ("U1", "U2"):
                    assert abs(off_middle) < 1.0, (code, off_middle)
    shared = [bay for bay, n in used.items() if n > 1]
    assert len(shared) == 1 and shared[0][0] == "COL00" and used[shared[0]] == 2
    assert sum(used.values()) == 137


def test_modelled_position_count():
    from src.warehouse import Warehouse

    report = _json("docs", "data", "validation_report.json")
    assert len(Warehouse().positions) == report["static_sanity"]["modelled_positions"] == 3101


# ── run outputs ─────────────────────────────────────────────────────────────

def test_policy_summary_is_the_mean_of_the_replications():
    summary = _json("docs", "data", "policy_summary.json")
    per_policy = {}
    with open(os.path.join(DATA, "kpi_by_replication.csv"), newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            per_policy.setdefault(row["policy"], []).append(row)
    assert set(per_policy) == set(summary) == set(POLICIES)
    for name, rows in per_policy.items():
        assert len(rows) == 20
        assert sorted(int(r["seed"]) for r in rows) == list(range(42, 62))
        for key in ("avg_lead_time", "avg_total_wait", "reach_truck_utilization",
                    "throughput_orders_per_day", "avg_walk_distance", "avg_prep_time"):
            mean = sum(float(r[key]) for r in rows) / len(rows)
            assert mean == pytest.approx(summary[name][key], rel=1e-5), (name, key)


def test_lead_time_is_preparation_plus_operator_queue():
    for name, s in _json("docs", "data", "policy_summary.json").items():
        assert s["avg_prep_time"] + s["avg_op_queue_wait"] == pytest.approx(
            s["avg_lead_time"], rel=1e-3), name


@pytest.mark.parametrize("name", sorted(POLICIES))
def test_timeline_is_complete_and_matches_the_pick_counts(name):
    key, csv_prefix = POLICIES[name]
    picks = Counter()
    kinds = Counter()
    with open(os.path.join(DOCS, "timeline", f"sim_timeline_{key}.jsonl"), encoding="utf-8") as f:
        for line in f:
            ev = json.loads(line)
            kinds[ev["type"]] += 1
            if ev["type"] == "header":
                assert ev["policy"] == name
                assert ev["coord_system"] == "layout_m"
            elif ev["type"] == "pick":
                picks[ev["rack"]] += 1
            elif ev["type"] == "kardex_pick":
                picks["KDX"] += 1
    assert kinds["header"] == kinds["footer"] == 1
    # Kits still being prepared at the cut-off have a start but no completion.
    assert 0 < kinds["order_done"] <= kinds["order_start"]
    if csv_prefix is None:
        return
    with open(os.path.join(DATA, f"{csv_prefix}_picks_per_rack.csv"), newline="", encoding="utf-8") as f:
        published = {r["rack_id"]: int(r["pick_count"]) for r in csv.DictReader(f)}
    assert dict(picks) == published


def test_viewer_only_fetches_files_that_exist():
    """Every ./data, ./timeline and ./vendor path named in the viewer resolves."""
    html = _text("docs", "sim_v2.html")
    paths = set(re.findall(r"['\"`]\./((?:data|timeline|vendor)/[^'\"`$]+)['\"`]", html))
    paths |= {f"timeline/sim_timeline_{key}.jsonl" for key, _ in POLICIES.values()}
    assert len(paths) > 10
    missing = sorted(p for p in paths if not os.path.exists(os.path.join(DOCS, p)))
    assert not missing, missing


# ── confidentiality ─────────────────────────────────────────────────────────

def test_published_files_name_no_materials():
    """Partner material numbers stay in output/ (see src/mirror.py)."""
    timeline_dir = os.path.join(DOCS, "timeline")
    for name in sorted(os.listdir(timeline_dir)):
        with open(os.path.join(timeline_dir, name), "rb") as f:
            assert b'"material"' not in f.read(), name
    per_material = sorted(
        n for n in os.listdir(DATA)
        if n.endswith(("_picks_per_material.csv", "_assignments.csv"))
        or n == "bin_validation_errors.csv")
    assert not per_material, per_material


def test_timeline_mirror_drops_the_material_field():
    from src.mirror import strip_material_field

    recorded = (
        b'{"type": "pick", "pos_id": "D-07-03-L1", "material": "AB\\"12", "xy": [1.0, 2.5], "t": 0.5}\n'
        b'{"type": "kardex_pick", "station": [3.0, 4.0], "material": "X1"}\n'
        b'{"material": null, "t": 1}\n'
        b'{"type": "order_done", "n_picks": 4}\n'
    )
    assert strip_material_field(recorded) == (
        b'{"type": "pick", "pos_id": "D-07-03-L1", "xy": [1.0, 2.5], "t": 0.5}\n'
        b'{"type": "kardex_pick", "station": [3.0, 4.0]}\n'
        b'{"t": 1}\n'
        b'{"type": "order_done", "n_picks": 4}\n'
    )
