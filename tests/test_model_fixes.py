"""Regression tests for defects found after submission.

None of them needs partner data: they run on config/layout.json with
made-up materials.
"""

import math

import pytest
from scipy import stats

from src import analyze
from src.slotting import LineAwareSlottingPolicy, TravelDistancePolicy
from src.warehouse import Warehouse


def _materials(n):
    return [{"material_id": f"M{i:03d}", "consumption": 0.0} for i in range(n)]


def test_line_aware_slots_each_material_from_its_own_line():
    """The policy used to be handed line names that never matched the layout,
    so every material was slotted from the central kitting point."""
    warehouse = Warehouse()
    lines = {e["name"]: tuple(e["kitting_point"])
             for e in warehouse.layout["production_lines"]}
    materials = _materials(61)
    picks = {m["material_id"]: 200 - i for i, m in enumerate(materials)}
    to_line = {}
    for i, m in enumerate(materials[:60]):
        to_line[m["material_id"]] = ("F400", "MCSET")[i % 2]
    to_line["M060"] = "A LINE WITHOUT A KITTING CELL"

    policy = LineAwareSlottingPolicy(picks_by_material=picks, material_to_line=to_line)
    policy.assign(materials, warehouse)

    assert policy.placed_by_line == 60
    assert policy.placed_centrally == 1

    def mean_distance(line, origin):
        ds = []
        for mid, name in to_line.items():
            if name != line:
                continue
            for pid in warehouse.material_locations[mid]:
                pos = warehouse.positions[pid]
                ds.append(math.dist((pos.x, pos.y), origin))
        return sum(ds) / len(ds)

    for line, other in (("F400", "MCSET"), ("MCSET", "F400")):
        assert mean_distance(line, lines[line]) < mean_distance(line, lines[other])
        for mid, name in to_line.items():
            if name == line:
                assert not any(warehouse.needs_reach_truck(pid)
                               for pid in warehouse.material_locations[mid])


def test_travel_distance_ranks_by_picks_not_by_unit_consumption():
    """A material missing from the dispatch records used to be ranked by its
    consumption in units, ahead of every material that is actually picked."""
    nearest = Warehouse().get_available_positions()
    warehouse = Warehouse()
    materials = _materials(30)
    picks = {f"M{i:03d}": 10 - i for i in range(10)}        # M000 is picked most
    for m in materials[10:]:
        m["consumption"] = 1_000_000.0                       # never picked, huge unit count

    TravelDistancePolicy(picks_by_material=picks).assign(materials, warehouse)

    holder = {pid: mid for mid, pids in warehouse.material_locations.items() for pid in pids}
    assert [holder[pid] for pid in nearest[:10]] == [f"M{i:03d}" for i in range(10)]


def test_rack_face_follows_the_declared_side():
    """Both rack faces used to be offered on every trip, so the nearer one won
    and kit_corridor_side / rt_aisle_side had no effect."""
    warehouse = Warehouse()
    checked = 0
    for rack in "ABCDEFG":
        pid = next(p for p, pos in warehouse.positions.items()
                   if pos.rack_id == rack and pos.level == 0 and p.split("-")[1] == "06")
        pos = warehouse.positions[pid]
        segment = warehouse._segment_for_position(pid)
        sign = {"east": 1, "west": -1}
        kit = warehouse.access_point_for_position(pid, mode="operator")
        rt = warehouse.access_point_for_position(pid, mode="reach_truck")
        assert (kit[0] - pos.x) * sign[segment["kit_corridor_side"]] > 0
        assert (rt[0] - pos.x) * sign[segment["rt_aisle_side"]] > 0
        # Arriving at the other face must not change the face that is used.
        assert warehouse.access_point_for_position(pid, mode="operator", from_xy=rt) == kit
        assert warehouse.access_point_for_position(pid, mode="reach_truck", from_xy=kit) == rt
        checked += 1
    assert checked == 7


def test_holm_adjustment():
    assert analyze._holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert analyze._holm([0.5, 0.9]) == pytest.approx([1.0, 1.0])


def test_blocked_anova_equals_the_paired_t_test_for_two_policies():
    a = [10.0, 14.0, 9.0, 16.0, 12.0]
    b = [11.5, 15.0, 10.8, 17.9, 13.1]
    blocked = analyze._anova_blocked({"a": a, "b": b})
    t, p = stats.ttest_rel(a, b)
    assert blocked["F"] == pytest.approx(t ** 2)
    assert blocked["p_value"] == pytest.approx(p)
    assert (blocked["df_policy"], blocked["df_block"], blocked["df_error"]) == (1, 4, 4)


def test_less_resource_time_for_the_same_work_counts_as_better():
    direction = {key: d for key, d, _label in analyze.METRICS}
    assert direction["reach_truck_utilization"] == "lower"
    assert direction["operator_utilization"] == "lower"
