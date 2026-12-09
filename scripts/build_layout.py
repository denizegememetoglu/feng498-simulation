#!/usr/bin/env python
"""Build the rack layout and the viewer scene from the drawing geometry.

Input:  config/dwg_geometry.json, written by scripts/extract_dwg.py from the
        partner's drawing. This script does not need the drawing itself.
Output: config/layout.json         rack segments with the centre of every bay,
                                   in metres; production-line kitting points.
                                   All other keys are kept as they are.
        docs/layout.json           copy served next to the viewer
        docs/viewer_layout_v1.json the 3D scene, in drawing centimetres

    python scripts/build_layout.py          # write the three files
    python scripts/build_layout.py --check  # fail if they are out of date

The simulation frame is the drawing turned a quarter turn, at true scale:
simulation x runs from north to south, simulation y from west to east, and
1 cm in the drawing is 0.01 m. Bay codes, levels, pallet counts and bay
overrides (the keys the SAP bin data joins on) and the aisle sides come from
config/layout.json and are not changed here.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEOMETRY = ROOT / "config" / "dwg_geometry.json"
LAYOUT = ROOT / "config" / "layout.json"
LAYOUT_MIRROR = ROOT / "docs" / "layout.json"
SCENE = ROOT / "docs" / "viewer_layout_v1.json"
RACK_MAPPING = ROOT / "config" / "rack_mapping_dwg_to_sap.json"

# Drawing (cm; x east, y north) -> simulation (m).
AX, BX = -0.01, 48.70   # sim_x = AX * cad_y + BX
CY, DY = 0.01, -15.00   # sim_y = CY * cad_x + DY

# Which drawn rack holds which bays, segment by segment in the order of
# config/layout.json. `slots` picks bays of the drawn rack, counted west to
# east along a row and south to north along a column. `order` says whether the
# bay codes run with that count ("asc") or against it ("desc").
_UNVERIFIED = "direction kept from the earlier layout, not confirmed on site"
SECTIONS: dict[str, list[dict]] = {
    "A": [dict(rack="ROW11", slots=(1, 12), order="asc",
               direction="A2 west, A12 east; " + _UNVERIFIED,
               drawn="row ROW11; its west bay, over the portal, has no bay code (A1 is not used)")],
    "B": [dict(rack="ROW10", slots=(0, 12), order="desc",
               direction="B1 east, B12 west (factory photo and B.pdf)",
               drawn="row ROW10; B7 has been dismantled since the drawing was made, its "
                     "positions are kept because SAP still names them")],
    "C": [dict(rack="ROW09", slots=(0, 12), order="desc",
               direction="C1 east, C12 west; " + _UNVERIFIED, drawn="row ROW09")],
    "D": [dict(rack="ROW08", slots=(0, 12), order="asc",
               direction="D1 west, D12 east; " + _UNVERIFIED, drawn="row ROW08")],
    "E": [dict(rack="ROW06", slots=(0, 12), order="desc",
               direction="E1 east, E12 west (factory photo and E.pdf)",
               drawn="row ROW06; its east end is drawn twice (a revision over the original), "
                     "taken as one bay, E1")],
    "F": [dict(rack="ROW07", slots=(0, 12), order="asc",
               direction="F1 west, F12 east; " + _UNVERIFIED, drawn="row ROW07")],
    "G": [dict(rack="ROW05", slots=(0, 12), order="asc",
               direction="G1 west, G12 east; " + _UNVERIFIED, drawn="row ROW05")],
    "H": [dict(rack="ROW04", slots=(0, 11), order="desc",
               direction="H1 east, H11 west; " + _UNVERIFIED,
               drawn="row ROW04, back to back with I")],
    "I": [dict(rack="ROW03", slots=(0, 11), order="asc",
               direction="I1 west, I11 east; " + _UNVERIFIED,
               drawn="row ROW03, back to back with H")],
    "J": [
        dict(rack="COL01", slots=(0, 1), order="desc", direction="single bay",
             drawn="column COL01, a single bay south of the west end of row ROW02"),
        dict(rack="ROW02", slots=(0, 11), order="asc", direction="J2 west, J12 east (J.pdf)",
             drawn="row ROW02, the south arm"),
        dict(rack="XEL00", slots=(0, 1), order="asc", direction="single bay",
             drawn="element XEL00, the small rack drawn crossed out (J13, 182 cm in J.pdf)"),
        dict(rack="ROW01", slots=(0, 1), order="asc", direction="single bay",
             drawn="row ROW01, a single bay at the south-east corner"),
        dict(rack="COL02", slots=(0, 4), order="asc", direction="J15 south, J18 north (J.pdf)",
             drawn="column COL02, the east leg"),
    ],
    "U": [
        dict(rack="COL00", portal=True, order="asc", direction="single bay",
             drawn="column COL00, the bay over the pedestrian portal at its north end (U1)"),
        dict(rack="COL00", slots=(0, 12), until_portal=True, order="desc",
             direction="U2 north, U13 south (U.pdf)", drawn="column COL00, the west leg"),
        dict(rack="ROW00", slots=(0, 1), order="asc", direction="single bay",
             drawn="row ROW00, a single bay south of the west leg (U14)"),
    ],
}

# Kitting points of the production lines that have a labelled cell in the
# drawing: the label's position along the aisle, on the centre line of the
# aisle between the two named rows (or at the label itself).
LINE_POINTS = {
    "F400": ("(F400)", ("ROW05", "ROW06")),
    "SM6-36": ("(SM6-Premset)", ("ROW07", "ROW08")),
    "PREMSET": ("(SM6-Premset)", ("ROW07", "ROW08")),
    "MCSET": ("(MCset-Aksesuar)", None),
}

# The 3D scene keeps the rack numbering the viewer was written against.
SCENE_RACKS = [
    ("ROW00", "U", "u-kucuk-rf-stub", False),
    ("ROW01", "J", "j-se-stub", False),
    ("ROW02", "J", "j-south-arm", False),
    ("ROW03", "I", "small", True),
    ("ROW04", "H", "small", True),
    ("ROW05", "G", "normal", True),
    ("ROW06", "E", "normal", True),
    ("ROW07", "F", "normal", True),
    ("ROW08", "D", "normal", True),
    ("ROW09", "C", "normal", True),
    ("ROW10", "B", "normal", True),
    ("ROW11", "A", "normal", True),
    ("COL00", "U", "perpendicular", True),
    ("COL01", "J", "j-fragment", False),
    ("XEL00", "J", "j-kucuk-rf", False),
    ("COL02", "J", "j-east-vertical", False),
]

# Scene props that are not rack geometry (sizes are not in the drawing).
SPECIAL_OBJECTS = [
    {"kind": "trash_bin", "x": 5682.55, "y": 654.6, "label": "ÇÖP KOVASI", "size_cm": [50, 50, 95]},
    {"kind": "column", "x": 2125.72, "y": 2061.74, "label": "structural column near (F400)",
     "diameter_cm": 48, "height_cm": 480},
    {"kind": "flow_arrows", "x_start": 3900, "y": 650, "x_step": -280, "count": 7,
     "dir": [-1, 0, 0], "label": "incoming kit flow indicator at south-edge"},
]

SEGMENT_KEYS = ("start", "end", "bays", "bay_code_start", "bay_width_m", "levels",
                "pallets_per_bay", "pallet_count", "position_offset", "bay_overrides",
                "kit_corridor_side", "rt_aisle_side", "bay_centers")


def to_sim(cad_x: float, cad_y: float) -> list[float]:
    return [round(AX * cad_y + BX, 3), round(CY * cad_x + DY, 3)]


def _point(rack: dict, along: float) -> list[float]:
    if rack["dir"] == "x":
        return to_sim(along, rack["centre"])
    return to_sim(rack["centre"], along)


def section_slots(rack: dict, spec: dict) -> list[list[float]]:
    """The drawn bays a segment uses, in drawing order (west->east, south->north)."""
    slots = [list(s) for s in rack["slots"]]
    if spec.get("portal"):
        return [[rack["portals"][-1][0], slots[-1][1]]]
    lo, hi = spec["slots"]
    chosen = slots[lo:hi]
    if spec.get("until_portal"):
        chosen[-1][1] = rack["portals"][-1][0]
    return chosen


def segment_geometry(rack: dict, spec: dict) -> dict:
    slots = section_slots(rack, spec)
    if spec["order"] == "desc":
        slots = slots[::-1]
        start, end = slots[0][1], slots[-1][0]
    else:
        start, end = slots[0][0], slots[-1][1]
    widths = [abs(b - a) for a, b in slots]
    return {
        "start": _point(rack, start),
        "end": _point(rack, end),
        "bays": len(slots),
        "bay_width_m": round(sum(widths) / len(widths) / 100, 3),
        "bay_centers": [_point(rack, (a + b) / 2) for a, b in slots],
    }


def rack_depth_m(geometry: dict) -> float:
    """Outer face to outer face: beam centre lines 100 cm apart, beams 5 cm thick."""
    spacings = {round(r["beam_lines"][1] - r["beam_lines"][0], 1)
                for r in geometry["racks"] if r["id"].startswith(("ROW", "COL"))}
    if len(spacings) != 1:
        raise ValueError(f"racks drawn with different depths: {sorted(spacings)}")
    return round((spacings.pop() + 5.0) / 100, 3)


def build_layout(layout: dict, geometry: dict) -> dict:
    racks = {r["id"]: r for r in geometry["racks"]}
    out = copy.deepcopy(layout)
    for rack in out["racks"]:
        specs = SECTIONS[rack["id"]]
        if len(specs) != len(rack["segments"]):
            raise ValueError(f"{rack['id']}: {len(rack['segments'])} segments, {len(specs)} sections")
        new_segments = []
        for seg, spec in zip(rack["segments"], specs):
            geo = segment_geometry(racks[spec["rack"]], spec)
            if geo["bays"] != seg["bays"]:
                raise ValueError(f"{rack['id']} {spec['rack']}: drawing has {geo['bays']} bays, "
                                 f"layout has {seg['bays']}")
            merged = {k: v for k, v in seg.items() if not k.startswith("_")}
            merged.update(geo)
            ordered = {k: merged.pop(k) for k in SEGMENT_KEYS if k in merged}
            ordered.update(merged)
            ordered["_drawn_as"] = spec["drawn"]
            ordered["_bay_direction"] = spec["direction"]
            new_segments.append(ordered)
        for key in [k for k in rack if k.startswith("_")]:
            del rack[key]
        rack["segments"] = new_segments
        rack["_source"] = "config/dwg_geometry.json via scripts/build_layout.py"

    labels = {l["text"]: l for l in geometry["labels"]}
    for line in out.get("production_lines", []):
        if line["name"] not in LINE_POINTS:
            continue
        text, between = LINE_POINTS[line["name"]]
        label = labels[text]
        if between:
            y = (racks[between[0]]["centre"] + racks[between[1]]["centre"]) / 2
            where = f"on the aisle centre line between rows {between[0]} and {between[1]}"
        else:
            y = label["y"]
            where = "at the label"
        line["kitting_point"] = to_sim(label["x"], y)
        line["_source"] = f"drawing label {text}, {where} (scripts/build_layout.py)"

    out["rack_depth_m"] = rack_depth_m(geometry)
    out["_source"] = ("Racks and production-line kitting points: scripts/build_layout.py from "
                      "config/dwg_geometry.json (the partner's drawing, read by scripts/extract_dwg.py).")
    out["_provenance"] = (f"Drawing frame (cm) to simulation frame (m): sim_x = {BX:.2f} - cad_y/100, "
                          f"sim_y = cad_x/100 - {-DY:.2f}. Bay codes, levels, pallet counts and bay "
                          "overrides (the SAP join keys) and the aisle sides are kept from the "
                          "earlier layout.")
    out["_notes"] = [
        "Each bay sits at the centre of its drawn bay (bay_centers), at true scale.",
        "The building outline, the central kitting area, the Kardex zone and stations, the "
        "trolley staging strip, the decorations and the reach-truck depot are not in the "
        "drawing. They are approximate and were moved with the racks when the layout was "
        "put at true scale (December 2026); see ASSUMPTIONS.md section 28.",
    ]
    return out


def build_scene(geometry: dict, level_heights: dict) -> dict:
    racks = {r["id"]: r for r in geometry["racks"]}
    rows = []
    for idx, (rid, letter, role, label) in enumerate(SCENE_RACKS):
        r = racks[rid]
        # Uprights at the bay boundaries only: the doubled east end of row
        # ROW06 has two more, from the version drawn underneath.
        posts = sorted({p for slot in r["slots"] for p in slot})
        lo, hi = posts[0], posts[-1]
        c = r["centre"]
        if r["dir"] == "x":
            x0, x1, y0, y1 = lo, hi, round(c - 50, 2), round(c + 50, 2)
        else:
            x0, x1, y0, y1 = round(c - 50, 2), round(c + 50, 2), lo, hi
        rows.append({
            "codex_idx": idx, "drawing_id": rid, "letter": letter, "role": role,
            "label": label, "skip": False, "dir": r["dir"],
            "x0": x0, "x1": x1, "y0": y0, "y1": y1,
            "bays": len(r["slots"]),
            "bay_pitch_cm": round((hi - lo) / len(r["slots"]), 2),
            "posts": posts,
            "level_heights_cm": level_heights[letter],
        })
    xs = [v for r in rows for v in (r["x0"], r["x1"])]
    ys = [v for r in rows for v in (r["y0"], r["y1"])]
    return {
        "schema_version": "1.0",
        "_source": "config/dwg_geometry.json (the partner's drawing, read by scripts/extract_dwg.py)",
        "_provenance": "scripts/build_layout.py",
        "_unit": "cm",
        "_axes": "drawing frame: x east, y north",
        "_rack_height_cm": 700,
        "_rack_levels_m_default": [0.61, 1.36, 2.06, 2.91, 3.76, 4.61, 5.46, 6.31, 7.0],
        "_bounds": {"min_x": min(xs), "max_x": max(xs), "min_y": min(ys), "max_y": max(ys)},
        "racks": rows,
        "floor_labels": [{"text": l["text"], "x": l["x"], "y": l["y"],
                          "axis_x": l["axis"][0], "axis_y": l["axis"][1]}
                         for l in geometry["labels"]],
        "special_objects": SPECIAL_OBJECTS,
    }


def _dump(data: dict, indent: int) -> str:
    return json.dumps(data, ensure_ascii=False, indent=indent) + "\n"


def outputs() -> dict[Path, str]:
    geometry = json.loads(GEOMETRY.read_text(encoding="utf-8"))
    layout = json.loads(LAYOUT.read_text(encoding="utf-8"))
    heights = json.loads(RACK_MAPPING.read_text(encoding="utf-8"))["_level_heights_cm_by_letter"]
    layout_text = _dump(build_layout(layout, geometry), 2)
    return {
        LAYOUT: layout_text,
        LAYOUT_MIRROR: layout_text,
        SCENE: _dump(build_scene(geometry, heights), 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="report files that differ from a fresh build, change nothing")
    args = ap.parse_args()
    stale = []
    for path, text in outputs().items():
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        stale.append(path.relative_to(ROOT))
        if not args.check:
            path.write_text(text, encoding="utf-8")
    verb = "out of date" if args.check else "written"
    for p in stale:
        print(f"{verb}: {p}")
    if not stale:
        print("up to date")
    return 1 if (args.check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
