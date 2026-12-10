#!/usr/bin/env python3
"""
am_buildprep.py - first-pass build-prep analysis for metal LPBF
(EOS M290 / EOS M280 / Renishaw AM250).

What it does
  1. Loads STL/OBJ/3MF/PLY (STEP must be tessellated first - export STL from CAD/Magics).
  2. Scores candidate orientations: downskin (overhang) area, support-contact area,
     build height / layer count, plate contact, max layer area (recoater load), footprint.
  3. Nests the chosen orientations onto the machine plate (shelf packing, part spacing,
     edge margin, optional Z-rotation off the recoater).
  4. Rough build-time estimate (layers x recoat time + exposed volume / volume rate).

It is a DECISION AID, not a replacement for Magics/EOSPRINT/QuantAM checks.
Thresholds are defaults - override them with your house rules.

Usage
  python am_buildprep.py part1.stl part2.stl --machine M290 --qty 4,2 \
      --layer 40 --overhang 45 --out report
  python am_buildprep.py part.stl --machine AM250 --samples 300 --top 5

Outputs report.json and report.md (and prints the markdown).
"""
import argparse, json, math, sys
import numpy as np
import trimesh

# ---------------------------------------------------------------- machine profiles
# Plate XY is the usable build area; z_max includes plate thickness on EOS data sheets.
MACHINES = {
    "M290": dict(name="EOS M 290", plate_xy=(250.0, 250.0), z_max=325.0, plate_thk=25.0,
                 laser="1 x 400 W Yb fiber, ~100 um focus", recoat_s=10.0,
                 recoater_axis="x", note="EOSPRINT 2.x; EOS gas flow and recoater directions are fixed - confirm on your machine."),
    "M280": dict(name="EOS(INT) M 280", plate_xy=(250.0, 250.0), z_max=325.0, plate_thk=25.0,
                 laser="1 x 200 or 400 W Yb fiber, variable focus 100-500 um", recoat_s=12.0,
                 recoater_axis="x", note="Runs PSW 3.x - jobs come from Magics EOS build processor / RP Tools, not EOSPRINT."),
    "AM250": dict(name="Renishaw AM250", plate_xy=(250.0, 250.0), z_max=300.0, plate_thk=15.0,
                  laser="200 W (some 400 W) modulated fiber, ~70 um spot; point distance + exposure time",
                  recoat_s=12.0, recoater_axis="x",
                  note="Builds prepared in QuantAM or Magics Renishaw BP (.mtt). Z extendable to 360 mm on some units. Plate thickness varies - set yours."),
}

def unit_dirs(n):
    """Fibonacci sphere directions (candidate 'up' vectors)."""
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    return np.c_[np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)]

def canonical_dirs():
    d = [(0,0,1),(0,0,-1),(1,0,0),(-1,0,0),(0,1,0),(0,-1,0)]
    s = 1 / math.sqrt(2)
    for a in [(1,0,1),(-1,0,1),(0,1,1),(0,-1,1),(1,0,-1),(-1,0,-1),(0,1,-1),(0,-1,-1),
              (1,1,0),(1,-1,0),(-1,1,0),(-1,-1,0)]:
        d.append(tuple(np.array(a) * s))
    return np.array(d, float)

def rot_to_z(up):
    """Rotation matrix taking vector `up` to +Z."""
    return trimesh.geometry.align_vectors(np.asarray(up, float), [0, 0, 1])

def score_orientation(mesh, up, overhang_deg, layer_um, recoat_s, plate_tol=0.05):
    m = mesh.copy()
    m.apply_transform(rot_to_z(up))
    m.apply_translation([0, 0, -m.bounds[0][2]])
    n, a = m.face_normals, m.area_faces
    zc = m.triangles_center[:, 2]
    # face is downskin if it faces down and is flatter than the critical angle
    # (angle measured from the build plate / horizontal).
    crit = -math.cos(math.radians(overhang_deg))
    down = n[:, 2] < crit
    on_plate = zc < plate_tol
    overhang_area = float(a[down & ~on_plate].sum())
    plate_contact = float(a[down & on_plate].sum())
    # weight overhangs by how flat they are (flat ceilings are worst)
    flatness = np.clip((-n[:, 2] - (-crit)) / (1 + crit + 1e-9), 0, 1)
    weighted_overhang = float((a * flatness)[down & ~on_plate].sum())
    # support projected height ~ how tall supports must be (material + removal effort)
    support_vol_proxy = float((a * -n[:, 2] * zc)[down & ~on_plate].sum())
    h = float(m.extents[2])
    layers = int(math.ceil(h / (layer_um / 1000.0)))
    # footprint and max cross-section
    try:
        fp = trimesh.path.polygons.projected(m, normal=[0, 0, 1])
        footprint = float(fp.area) if fp is not None else float(m.extents[0] * m.extents[1])
    except Exception:
        footprint = float(m.extents[0] * m.extents[1])
    max_layer = 0.0
    try:
        heights = np.linspace(h * 0.02, h * 0.98, 24)
        secs = m.section_multiplane(plane_origin=[0, 0, 0], plane_normal=[0, 0, 1], heights=heights)
        areas = [s.area for s in secs if s is not None]
        max_layer = float(max(areas)) if areas else 0.0
    except Exception:
        pass
    return dict(up=[round(float(x), 4) for x in up], height_mm=round(h, 2), layers=layers,
                recoat_time_h=round(layers * recoat_s / 3600, 2),
                overhang_area_mm2=round(overhang_area, 1),
                weighted_overhang_mm2=round(weighted_overhang, 1),
                support_volume_proxy=round(support_vol_proxy, 0),
                plate_contact_mm2=round(plate_contact, 1),
                footprint_mm2=round(footprint, 1), max_layer_area_mm2=round(max_layer, 1),
                xy_extents=[round(float(m.extents[0]), 1), round(float(m.extents[1]), 1)])

def rank(results, z_avail, w):
    def norm(key):
        v = np.array([r[key] for r in results], float)
        rng = v.max() - v.min()
        return (v - v.min()) / rng if rng > 0 else np.zeros_like(v)
    s = (w["overhang"] * norm("weighted_overhang_mm2") + w["support"] * norm("support_volume_proxy")
         + w["height"] * norm("height_mm") + w["layer"] * norm("max_layer_area_mm2")
         + w["footprint"] * norm("footprint_mm2"))
    for r, sc in zip(results, s):
        r["score"] = round(float(sc), 4)  # lower is better
        r["fits_z"] = r["height_mm"] <= z_avail
    return sorted(results, key=lambda r: (not r["fits_z"], r["score"]))

def dedupe(ranked, min_angle_deg=10):
    out = []
    for r in ranked:
        u = np.array(r["up"])
        if all(math.degrees(math.acos(np.clip(np.dot(u, np.array(o["up"])), -1, 1))) > min_angle_deg for o in out):
            out.append(r)
    return out

def nest(items, plate_xy, spacing, margin, zrot_deg):
    """Shelf packing of rotated bounding rectangles. items: list of (label, dx, dy)."""
    W, H = plate_xy[0] - 2 * margin, plate_xy[1] - 2 * margin
    c, s = abs(math.cos(math.radians(zrot_deg))), abs(math.sin(math.radians(zrot_deg)))
    rects = []
    for lab, dx, dy in items:
        rects.append((lab, dx * c + dy * s, dx * s + dy * c))
    rects.sort(key=lambda r: -r[2])
    placed, unplaced = [], []
    x = y = shelf_h = 0.0
    for lab, w, h in rects:
        if w > W or h > H:
            unplaced.append(lab); continue
        if x + w > W:
            x, y, shelf_h = 0.0, y + shelf_h + spacing, 0.0
        if y + h > H:
            unplaced.append(lab); continue
        placed.append(dict(part=lab, x_center=round(margin + x + w / 2 - plate_xy[0] / 2, 1),
                           y_center=round(margin + y + h / 2 - plate_xy[1] / 2, 1),
                           bbox_w=round(w, 1), bbox_h=round(h, 1), z_rot_deg=zrot_deg))
        x += w + spacing
        shelf_h = max(shelf_h, h)
    used = sum(p["bbox_w"] * p["bbox_h"] for p in placed)
    return placed, unplaced, round(100 * used / (plate_xy[0] * plate_xy[1]), 1)

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--machine", default="M290", choices=MACHINES.keys())
    ap.add_argument("--qty", default=None, help="comma list of quantities per file, e.g. 4,2")
    ap.add_argument("--layer", type=float, default=40, help="layer thickness um (default 40)")
    ap.add_argument("--overhang", type=float, default=45, help="critical overhang angle from plate, deg (default 45)")
    ap.add_argument("--samples", type=int, default=150, help="extra sampled orientations (0 = canonical only)")
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--spacing", type=float, default=5.0, help="part-to-part gap mm")
    ap.add_argument("--margin", type=float, default=5.0, help="plate edge margin mm")
    ap.add_argument("--zrot", type=float, default=10.0, help="Z rotation of parts off the recoater, deg")
    ap.add_argument("--plate-thk", type=float, default=None, help="override plate thickness mm")
    ap.add_argument("--recoat", type=float, default=None, help="override seconds per recoat")
    ap.add_argument("--vol-rate", type=float, default=None, help="exposed volume rate mm^3/s (from your material set data sheet)")
    ap.add_argument("--weights", default="overhang=0.35,support=0.2,height=0.2,layer=0.15,footprint=0.1")
    ap.add_argument("--units", default="mm", choices=["mm", "in", "m"])
    ap.add_argument("--out", default="buildprep_report")
    a = ap.parse_args(argv)

    mc = MACHINES[a.machine]
    plate_thk = a.plate_thk if a.plate_thk is not None else mc["plate_thk"]
    recoat = a.recoat if a.recoat is not None else mc["recoat_s"]
    z_avail = mc["z_max"] - plate_thk
    w = {k: float(v) for k, v in (kv.split("=") for kv in a.weights.split(","))}
    qty = [int(q) for q in a.qty.split(",")] if a.qty else [1] * len(a.files)
    scale = {"mm": 1.0, "in": 25.4, "m": 1000.0}[a.units]

    report = dict(machine=mc, settings=dict(layer_um=a.layer, overhang_deg=a.overhang, z_available_mm=z_avail,
                                            recoat_s=recoat, spacing=a.spacing, margin=a.margin, zrot=a.zrot),
                  parts=[], warnings=[])
    nest_items, total_vol, max_h = [], 0.0, 0.0
    dirs = canonical_dirs()
    if a.samples > 0:
        dirs = np.vstack([dirs, unit_dirs(a.samples)])

    for f, q in zip(a.files, qty):
        mesh = trimesh.load(f, force="mesh")
        if scale != 1.0:
            mesh.apply_scale(scale)
        info = dict(file=f, qty=q, triangles=int(len(mesh.faces)), watertight=bool(mesh.is_watertight),
                    volume_mm3=round(float(mesh.volume), 1) if mesh.is_watertight else None,
                    surface_mm2=round(float(mesh.area), 1), extents_mm=[round(float(x), 1) for x in mesh.extents])
        if not mesh.is_watertight:
            report["warnings"].append(f"{f}: mesh not watertight - fix in Magics (Fix Wizard) before slicing; volumes unreliable.")
        if mesh.extents.max() < 2 or mesh.extents.max() > 2000:
            report["warnings"].append(f"{f}: extents {info['extents_mm']} look wrong for mm - check --units.")
        res = [score_orientation(mesh, d, a.overhang, a.layer, recoat) for d in dirs]
        ranked = dedupe(rank(res, z_avail, w))
        info["top_orientations"] = ranked[: a.top]
        if not ranked[0]["fits_z"]:
            report["warnings"].append(f"{f}: no orientation fits available Z ({z_avail} mm).")
        best = ranked[0]
        for i in range(q):
            nest_items.append((f"{f.split('/')[-1]}#{i+1}", best["xy_extents"][0], best["xy_extents"][1]))
        if info["volume_mm3"]:
            total_vol += info["volume_mm3"] * q
        max_h = max(max_h, best["height_mm"])
        report["parts"].append(info)

    placed, unplaced, util = nest(nest_items, mc["plate_xy"], a.spacing, a.margin, a.zrot)
    layers = int(math.ceil(max_h / (a.layer / 1000.0)))
    est = dict(build_height_mm=round(max_h, 1), layers=layers, recoat_hours=round(layers * recoat / 3600, 1))
    if a.vol_rate:
        est["exposure_hours_parts_only"] = round(total_vol / a.vol_rate / 3600, 1)
        est["total_hours_rough"] = round(est["recoat_hours"] + est["exposure_hours_parts_only"] * 1.25, 1)
        est["note"] = "x1.25 allowance for contours/up-downskin/supports; calibrate against your real builds."
    report["nest"] = dict(placed=placed, unplaced=unplaced, plate_bbox_utilization_pct=util)
    report["estimate"] = est

    with open(a.out + ".json", "w") as fh:
        json.dump(report, fh, indent=2)
    md = [f"# Build-prep report - {mc['name']}", "",
          f"Layer {a.layer:g} um, overhang limit {a.overhang:g} deg, usable Z {z_avail:g} mm, recoat {recoat:g} s", ""]
    for p in report["parts"]:
        md += [f"## {p['file']} (qty {p['qty']})",
               f"Extents {p['extents_mm']} mm, volume {p['volume_mm3']} mm3, watertight {p['watertight']}", "",
               "| rank | up vector | height | overhang mm2 | support proxy | max layer mm2 | footprint mm2 | fits Z |",
               "|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(p["top_orientations"], 1):
            md.append(f"| {i} | {r['up']} | {r['height_mm']} | {r['overhang_area_mm2']} | {r['support_volume_proxy']:.0f} | "
                      f"{r['max_layer_area_mm2']} | {r['footprint_mm2']} | {r['fits_z']} |")
        md.append("")
    md += ["## Plate layout (shelf pack, plate-centred coords)", "",
           f"Placed {len(placed)}, unplaced {len(unplaced)} {unplaced if unplaced else ''}; bbox utilization {util}%", "",
           "| part | x | y | bbox w x h | z-rot |", "|---|---|---|---|---|"]
    md += [f"| {p['part']} | {p['x_center']} | {p['y_center']} | {p['bbox_w']} x {p['bbox_h']} | {p['z_rot_deg']} |" for p in placed]
    md += ["", "## Estimate", "", json.dumps(est), ""]
    if report["warnings"]:
        md += ["## Warnings", ""] + [f"- {x}" for x in report["warnings"]]
    open(a.out + ".md", "w").write("\n".join(md))
    print("\n".join(md))

if __name__ == "__main__":
    main()
