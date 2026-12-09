#!/usr/bin/env python
"""Read the rack geometry out of the warehouse drawing.

The drawing (SE Manisa Ambar Rafları.dwg) belongs to the industry partner and
is not in the repository. To extract it again, convert it with LibreDWG and run
this script on the DXF (needs ezdxf, see requirements-cad.txt):

    dwg2dxf -o drawing.dxf "SE Manisa Ambar Rafları.dwg"
    python scripts/extract_dwg.py drawing.dxf

It writes config/dwg_geometry.json, in the drawing's own frame: centimetres,
x to the east, y to the north. The DXF header declares millimetres, but every
drawn item is in centimetres (2.7 m beams, 1.05 m deep frames, aisles
dimensioned at 200, 300 and 320).

What the drawing holds, by layer:
  TRAVERS     beams, 5 cm thick, 270 or 200 long; a rack row is two beam
              lines 100 cm apart (front and back face)
  RAFLAR      uprights (10 x 5 cm) and frames (95 cm across the rack)
  0           70 cm pedestrian portals under a bay, drawn as short lines
  ince çizgi  dimensions, and the side members of one crossed-out element
  H           floor labels (KITTING, PUTAWAY, production lines)

A bay is the space between two neighbouring uprights that carries a beam. A
portal sits under the bay whose ground beam it shortens, so it belongs to that
bay. Overlapping beams (a revision drawn over the original at the east end of
one row) are merged into one bay.

scripts/build_layout.py turns this file into config/layout.json and the viewer
scene. It does not need the drawing.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import ezdxf
import ezdxf.bbox

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "config" / "dwg_geometry.json"

BEAM_MIN_LENGTH = 150.0     # cm; shorter TRAVERS pieces are end ticks
BEAM_MAX_THICKNESS = 10.0
LINE_TOLERANCE = 1.0        # beams within this of a common centre form one line
FACE_SPACING = 100.0        # beam centre lines of one rack are 100 cm apart
FACE_SPACING_TOLERANCE = 5.0
RACK_HALF_WIDTH = 56.0      # band around a rack centre line that holds its parts
POST_CLUSTER = 6.0          # upright and frame marks closer than this are one post
PORTAL_LENGTHS = (60.0, 80.0)


def _r(v: float) -> float:
    return round(float(v), 2)


def _bbox(entity) -> tuple[float, float, float, float] | None:
    kind = entity.dxftype()
    if kind == "LWPOLYLINE":
        pts = [(p[0], p[1]) for p in entity.get_points("xy")]
    elif kind == "LINE":
        pts = [(entity.dxf.start.x, entity.dxf.start.y), (entity.dxf.end.x, entity.dxf.end.y)]
    else:
        return None
    if not pts:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _shapes(msp) -> list[dict]:
    """Every LINE and LWPOLYLINE as a bounding box, duplicates dropped."""
    out, seen = [], set()
    for e in msp:
        box = _bbox(e)
        if box is None:
            continue
        layer = e.dxf.layer
        key = (layer, e.dxftype(), tuple(round(v, 1) for v in box))
        if key in seen:
            continue
        seen.add(key)
        closed = bool(e.closed) if e.dxftype() == "LWPOLYLINE" else False
        out.append({"layer": layer, "type": e.dxftype(), "box": box, "closed": closed})
    return out


def _along_across(box, direction):
    """(along0, along1, across0, across1) for a rack running in `direction`."""
    x0, y0, x1, y1 = box
    return (x0, x1, y0, y1) if direction == "x" else (y0, y1, x0, x1)


def _beams(shapes, layer):
    beams = []
    for s in shapes:
        if s["layer"] != layer or s["type"] != "LWPOLYLINE":
            continue
        x0, y0, x1, y1 = s["box"]
        w, h = x1 - x0, y1 - y0
        if max(w, h) < BEAM_MIN_LENGTH or min(w, h) > BEAM_MAX_THICKNESS:
            continue
        direction = "x" if w > h else "y"
        a0, a1, c0, c1 = _along_across(s["box"], direction)
        beams.append({"dir": direction, "centre": (c0 + c1) / 2, "span": (a0, a1)})
    return beams


def _beam_lines(beams):
    lines = []
    for b in sorted(beams, key=lambda b: (b["dir"], b["centre"])):
        line = lines[-1] if lines else None
        if line and line["dir"] == b["dir"] and abs(b["centre"] - line["centre"]) <= LINE_TOLERANCE:
            line["beams"].append(b)
            line["centre"] = sum(x["centre"] for x in line["beams"]) / len(line["beams"])
        else:
            lines.append({"dir": b["dir"], "centre": b["centre"], "beams": [b]})
    for line in lines:
        line["start"] = min(b["span"][0] for b in line["beams"])
        line["end"] = max(b["span"][1] for b in line["beams"])
    return lines


def _pair_lines(lines):
    """Pair beam lines 100 cm apart into racks (front face + back face)."""
    racks, used = [], set()
    for i, a in enumerate(lines):
        if i in used:
            continue
        for j in range(i + 1, len(lines)):
            b = lines[j]
            if j in used or b["dir"] != a["dir"]:
                continue
            gap = b["centre"] - a["centre"]
            overlap = min(a["end"], b["end"]) - max(a["start"], b["start"])
            if abs(gap - FACE_SPACING) <= FACE_SPACING_TOLERANCE and overlap > 0:
                used.update((i, j))
                racks.append({"dir": a["dir"], "faces": (a, b)})
                break
    return racks


def _cluster(values, tol):
    out = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def _posts(shapes, direction, centre, start, end):
    """Upright and frame positions along a rack."""
    marks = []
    for s in shapes:
        if s["layer"] != "RAFLAR":
            continue
        a0, a1, c0, c1 = _along_across(s["box"], direction)
        if c0 < centre - RACK_HALF_WIDTH or c1 > centre + RACK_HALF_WIDTH:
            continue
        if a1 < start - 30 or a0 > end + 30:
            continue
        along, across = a1 - a0, c1 - c0
        upright = s["closed"] and 8.0 <= along <= 12.0 and 3.0 <= across <= 7.0
        frame = along <= 6.0 and 90.0 <= across <= 100.0
        if upright or frame:
            marks.append((a0 + a1) / 2)
    return _cluster(marks, POST_CLUSTER)


def _portals(shapes, direction, centre, start, end):
    spans = set()
    for s in shapes:
        if s["layer"] != "0" or s["type"] != "LINE":
            continue
        a0, a1, c0, c1 = _along_across(s["box"], direction)
        if c1 - c0 > 0.5 or not (centre - RACK_HALF_WIDTH <= c0 <= centre + RACK_HALF_WIDTH):
            continue
        if not (PORTAL_LENGTHS[0] <= a1 - a0 <= PORTAL_LENGTHS[1]):
            continue
        if a1 < start - 100 or a0 > end + 100:
            continue
        spans.add((_r(a0), _r(a1)))
    return sorted(spans)


def _slots(beams, posts):
    """One bay per beam, bounded by the uprights on either side of it."""
    bays = []
    for b0, b1 in sorted({(b["span"][0], b["span"][1]) for b in beams}):
        left = [p for p in posts if p <= b0 + 2.0]
        right = [p for p in posts if p >= b1 - 2.0]
        lo = left[-1] if left else b0
        hi = right[0] if right else b1
        if bays and lo < bays[-1][1] - 1.0:      # overlaps the previous bay
            bays[-1][1] = max(bays[-1][1], hi)
        else:
            bays.append([lo, hi])
    return [[_r(a), _r(b)] for a, b in bays]


def _rack_record(shapes, direction, faces, beams):
    centre = sum(f["centre"] for f in faces) / 2
    start = min(f["start"] for f in faces)
    end = max(f["end"] for f in faces)
    portals = _portals(shapes, direction, centre, start, end)
    # A portal at either end extends the rack to the end frame beyond it.
    start = min([start] + [p[0] for p in portals])
    end = max([end] + [p[1] for p in portals])
    posts = _posts(shapes, direction, centre, start, end)
    return {
        "dir": direction,
        "centre": _r(centre),
        "beam_lines": [_r(f["centre"]) for f in faces],
        "posts": [_r(p) for p in posts],
        "beams": sorted({(_r(b["span"][0]), _r(b["span"][1])) for b in beams}),
        "portals": portals,
        "slots": _slots(beams, posts),
    }


def _labels(msp):
    out = []
    for e in msp:
        if e.dxftype() not in ("MTEXT", "TEXT"):
            continue
        text = e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
        text = " ".join((text or "").split())
        if not text:
            continue
        p = e.dxf.insert
        if e.dxftype() == "MTEXT" and e.dxf.hasattr("text_direction"):
            d = e.dxf.text_direction
            axis = (round(d.x, 4) + 0.0, round(d.y, 4) + 0.0)
        else:
            axis = (1.0, 0.0)
        height = e.dxf.get("char_height") if e.dxftype() == "MTEXT" else e.dxf.get("height")
        out.append({"text": text, "x": _r(p.x), "y": _r(p.y),
                    "axis": list(axis), "height": _r(height or 0)})
    return sorted(out, key=lambda l: (l["y"], l["x"]))


def _dimensions(msp):
    out = []
    for e in msp:
        if e.dxftype() != "DIMENSION":
            continue
        rec = {"value": _r(e.get_measurement())}
        for name, key in (("defpoint2", "from"), ("defpoint3", "to"), ("text_midpoint", "text_at")):
            v = e.dxf.get(name)
            if v is not None:
                rec[key] = [_r(v.x), _r(v.y)]
        out.append(rec)
    return sorted(out, key=lambda d: (d.get("text_at", [0, 0])[1], d.get("text_at", [0, 0])[0]))


def extract(dxf_path: str) -> dict:
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()
    shapes = _shapes(msp)

    racks = []
    for rack in _pair_lines(_beam_lines(_beams(shapes, "TRAVERS"))):
        beams = rack["faces"][0]["beams"] + rack["faces"][1]["beams"]
        racks.append(_rack_record(shapes, rack["dir"], rack["faces"], beams))
    rows = sorted((r for r in racks if r["dir"] == "x"), key=lambda r: r["centre"])
    cols = sorted((r for r in racks if r["dir"] == "y"), key=lambda r: r["centre"])
    for i, r in enumerate(rows):
        r["id"] = f"ROW{i:02d}"
    for i, r in enumerate(cols):
        r["id"] = f"COL{i:02d}"

    # A small rack drawn on the thin-line layer with a cross through it.
    elements = []
    for el in _pair_lines(_beam_lines(_beams(shapes, "ince çizgi"))):
        beams = el["faces"][0]["beams"] + el["faces"][1]["beams"]
        rec = _rack_record(shapes, el["dir"], el["faces"], beams)
        rec["id"] = f"XEL{len(elements):02d}"
        rec["note"] = "drawn on the thin-line layer with a cross through it"
        elements.append(rec)

    objects = []
    for s in shapes:
        if s["layer"] == "kolon":
            objects.append({"kind": "column", "box": [_r(v) for v in s["box"]]})
    for e in msp:
        if e.dxftype() == "HATCH" and e.dxf.layer == "AM_8":
            box = ezdxf.bbox.extents([e])
            if box.has_data:
                objects.append({"kind": "hatched area", "box": [
                    _r(box.extmin.x), _r(box.extmin.y), _r(box.extmax.x), _r(box.extmax.y)]})

    ext_min, ext_max = doc.header.get("$EXTMIN"), doc.header.get("$EXTMAX")
    keyed = [{"id": r.pop("id"), **r} for r in rows + cols + elements]
    return {
        "_source": ("SE Manisa Ambar Rafları.dwg (industry partner, not in the repository), "
                    "converted with LibreDWG dwg2dxf and read by scripts/extract_dwg.py"),
        "units": "cm",
        "axes": "drawing frame: x east, y north",
        "extents": [_r(ext_min[0]), _r(ext_min[1]), _r(ext_max[0]), _r(ext_max[1])],
        "racks": keyed,
        "labels": _labels(msp),
        "dimensions": _dimensions(msp),
        "objects": objects,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dxf")
    ap.add_argument("-o", "--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    data = extract(args.dxf)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(data['racks'])} racks, {len(data['labels'])} labels, "
          f"{len(data['dimensions'])} dimensions -> {args.out}")


if __name__ == "__main__":
    main()
