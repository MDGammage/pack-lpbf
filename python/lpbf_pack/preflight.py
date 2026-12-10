#!/usr/bin/env python3
"""
stl_preflight.py - free STL pre-flight for metal LPBF (EOS M290 / M280, Renishaw AM250)

Run this BEFORE am_buildprep.py and before Magics. It answers "is this mesh
safe and sane to plan a build with?" and, with --fix, writes a repaired copy.
It does not replace the Magics Fix Wizard; it catches problems early and
explains them in engineering terms.

Checks
  1. Units / scale sanity (inch-vs-mm guess) and envelope fit on each machine
  2. Mesh integrity: watertight, winding, inverted normals, degenerate and
     duplicate faces, non-manifold edges, open boundary loops, shell count
  3. Shell classification: solid bodies, internal voids (trapped powder),
     overlapping bodies (should be unioned), tiny debris shells
  4. Thin walls: ray cast inward from sampled surface points (local thickness)
  5. Narrow gaps: ray cast outward (features closer than this fuse in LPBF)
  6. Facet resolution: coarse faceting on curved surfaces, triangle count

Usage
  python stl_preflight.py part.stl [more.stl] [--units mm|in|m]
      [--min-wall 0.4] [--min-gap 0.3] [--samples 20000]
      [--fix] [--out preflight] [--no-plot]

Outputs  <out>.json, <out>.md (also printed), <out>_<part>.png heat maps,
         and <part>_fixed.stl when --fix is used (original never modified).
Exit code: 0 = PASS, 1 = WARN, 2 = FAIL (useful in scripts).

Dependencies (all free / open source):
  pip install trimesh rtree scipy manifold3d matplotlib
"""
import argparse, json, math, os, sys
import numpy as np
import trimesh

MACHINES = {  # usable XY and Z above plate (data-sheet values; confirm on your machines)
    "M290": dict(xy=(250.0, 250.0), z=325.0 - 25.0),
    "M280": dict(xy=(250.0, 250.0), z=325.0 - 25.0),
    "AM250": dict(xy=(250.0, 250.0), z=300.0 - 15.0),
}
SEV = {"PASS": 0, "INFO": 0, "WARN": 1, "FAIL": 2}


def finding(level, check, msg, **data):
    d = dict(level=level, check=check, msg=msg)
    d.update(data)
    return d


# ------------------------------------------------------------------ integrity
def integrity(m):
    out = []
    edges = m.edges_sorted
    uniq, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = int((counts == 1).sum())
    nonmanifold = int((counts > 2).sum())
    degenerate = int((m.area_faces < 1e-12).sum())
    fs = np.sort(m.faces, axis=1)
    dup = int(len(fs) - len(np.unique(fs, axis=0)))
    info = dict(triangles=int(len(m.faces)), watertight=bool(m.is_watertight),
                winding_consistent=bool(m.is_winding_consistent),
                boundary_edges=boundary, nonmanifold_edges=nonmanifold,
                degenerate_faces=degenerate, duplicate_faces=dup)
    if not m.is_watertight:
        loops = 0
        try:
            loops = len(m.outline().entities) if boundary else 0
        except Exception:
            pass
        info["open_loops"] = loops
        out.append(finding("FAIL", "watertight",
                           f"Mesh is open: {boundary} boundary edges in ~{loops} hole loop(s). "
                           "Slicers may drop or fill these unpredictably; volume and thickness checks are unreliable."))
    if nonmanifold:
        out.append(finding("FAIL", "non-manifold", f"{nonmanifold} edges shared by >2 faces (T-junction / touching bodies)."))
    if not m.is_winding_consistent:
        out.append(finding("FAIL", "winding", "Face winding is inconsistent (flipped triangles)."))
    if m.is_watertight and m.volume < 0:
        out.append(finding("FAIL", "normals", "Normals point inward (negative volume) - whole mesh is inverted."))
    if degenerate:
        out.append(finding("WARN", "degenerate", f"{degenerate} zero-area triangles."))
    if dup:
        out.append(finding("WARN", "duplicates", f"{dup} duplicate triangles."))
    if len(m.faces) > 2_000_000:
        out.append(finding("WARN", "size", f"{len(m.faces):,} triangles - slow in Magics/EOSPRINT; consider decimating."))
    if not out:
        out.append(finding("PASS", "integrity", "Watertight, manifold, consistent outward normals."))
    return info, out


# ------------------------------------------------------------------ shells
def shells(m, debris_mm3):
    out, rows = [], []
    parts = m.split(only_watertight=False)
    if len(parts) <= 1:
        return [dict(shell=0, kind="body", volume_mm3=round(float(m.volume), 2) if m.is_watertight else None)], out
    vols = []
    for p in parts:
        v = float(p.volume) if p.is_watertight else None
        vols.append(v)
    order = np.argsort([-(abs(v) if v is not None else 0) for v in vols])
    bodies = []  # indices of positive solids
    for i in order:
        p, v = parts[i], vols[i]
        kind = "open"
        if v is not None:
            if v < 0:
                kind = "void"
            else:
                kind = "body"
                # does it intersect/sit inside a larger body? (solid-in-solid = overlapping geometry)
                for j in bodies:
                    lo = np.maximum(p.bounds[0], parts[j].bounds[0]); hi = np.minimum(p.bounds[1], parts[j].bounds[1])
                    if (hi <= lo).any():
                        continue
                    probe_pts = np.vstack([p.vertices, p.triangles_center])
                    if parts[j].contains(probe_pts).any():
                        kind = f"overlaps-body-{j}"
                        break
                if kind == "body":
                    bodies.append(i)
        rows.append(dict(shell=int(i), kind=kind, volume_mm3=None if v is None else round(v, 3),
                         bbox=[round(float(x), 2) for x in p.extents]))
        if kind == "void":
            out.append(finding("FAIL", "trapped-powder",
                               f"Shell {i}: enclosed internal void ({abs(v):.2f} mm3) - unfused powder will be trapped. "
                               "Add a drain path or confirm it is intentional (e.g. damping pocket)."))
        elif kind.startswith("overlaps"):
            out.append(finding("WARN", "overlap",
                               f"Shell {i} intersects another body - overlapping/duplicate geometry double-exposes the overlap. "
                               "Union before slicing (--fix does this)."))
        elif kind == "body" and v is not None and v < debris_mm3:
            out.append(finding("WARN", "debris", f"Shell {i}: tiny loose body ({v:.4f} mm3) - likely export debris."))
        elif kind == "open":
            out.append(finding("FAIL", "open-shell", f"Shell {i} is open (not watertight)."))
    n_bodies = len(bodies)
    if n_bodies > 1 and not any(r["kind"].startswith("overlaps") for r in rows):
        out.append(finding("INFO", "multi-body", f"{n_bodies} separate solid bodies - confirm this file should hold several parts."))
    return rows, out


# ------------------------------------------------------------------ thickness / gaps
def ray_probe(m, n_samples, eps):
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        pts, fidx = trimesh.sample.sample_surface_even(m, n_samples)
    if len(pts) < n_samples * 0.5:
        pts, fidx = trimesh.sample.sample_surface(m, n_samples)
    nrm = m.face_normals[fidx]
    res = {}
    for name, sgn in (("thickness", -1.0), ("gap", 1.0)):
        d = sgn * nrm
        org = pts + d * eps
        loc, ray_i, tri_i = m.ray.intersects_location(org, d, multiple_hits=False)
        dist = np.full(len(pts), np.inf)
        if len(ray_i):
            dist[ray_i] = np.linalg.norm(loc - org[ray_i], axis=1) + eps
            if name == "thickness":
                # inward ray should exit through a face facing the same way (back face); keep all hits
                pass
            else:
                # outward ray must hit a face pointing back at us to be a real gap (not grazing)
                facing = (m.face_normals[tri_i] * d[ray_i]).sum(1) < 0
                bad = ray_i[~facing]
                dist[bad] = np.inf
        res[name] = dist
    return pts, nrm, res


def thickness_findings(m, pts, res, min_wall, min_gap, total_area):
    out = []
    t, g = res["thickness"], res["gap"]
    w = total_area / len(pts)  # area per sample
    stats = {}
    ft = np.isfinite(t)
    if ft.any():
        thin = ft & (t < min_wall)
        stats["thickness_min_mm"] = round(float(t[ft].min()), 3)
        stats["thickness_p01_mm"] = round(float(np.percentile(t[ft], 1)), 3)
        stats["thin_area_mm2"] = round(float(thin.sum() * w), 1)
        stats["thin_area_pct"] = round(100 * float(thin.mean()), 2)
        if thin.any():
            c = pts[thin].mean(0)
            lvl = "FAIL" if stats["thin_area_pct"] > 0.5 else "WARN"
            out.append(finding(lvl, "thin-wall",
                               f"{stats['thin_area_pct']}% of surface (~{stats['thin_area_mm2']} mm2) is thinner than {min_wall} mm "
                               f"(min {stats['thickness_min_mm']} mm). Near XYZ {np.round(c, 1).tolist()}. "
                               "Below ~2x spot / 3-4 hatch spacings walls may not form, warp, or lose dimension.",
                               centroid=np.round(c, 2).tolist()))
        else:
            out.append(finding("PASS", "thin-wall", f"No walls thinner than {min_wall} mm (min {stats['thickness_min_mm']} mm)."))
    fg = np.isfinite(g)
    if fg.any():
        narrow = fg & (g < min_gap)
        stats["gap_min_mm"] = round(float(g[fg].min()), 3)
        stats["narrow_gap_area_mm2"] = round(float(narrow.sum() * w), 1)
        if narrow.any():
            c = pts[narrow].mean(0)
            out.append(finding("WARN", "narrow-gap",
                               f"Opposing faces closer than {min_gap} mm (min {stats['gap_min_mm']} mm) over ~{stats['narrow_gap_area_mm2']} mm2 "
                               f"near XYZ {np.round(c, 1).tolist()} - these will likely fuse/sinter shut. "
                               "Check clearances, slots, threads, print-in-place features.",
                               centroid=np.round(c, 2).tolist()))
        else:
            out.append(finding("PASS", "narrow-gap", f"No facing gaps under {min_gap} mm (smallest {stats['gap_min_mm']} mm)."))
    else:
        out.append(finding("PASS", "narrow-gap", "No opposing faces found (no internal clearances)."))
    return stats, out


# ------------------------------------------------------------------ scale / envelope / facets
def scale_findings(m, units):
    out = []
    ext = np.sort(m.extents)[::-1]
    if units == "mm" and ext[0] < 12.0:
        out.append(finding("WARN", "units", f"Largest extent is only {ext[0]:.2f} mm - if this STL was exported in inches, rerun with --units in "
                                            f"(would be {ext[0]*25.4:.1f} mm)."))
    if ext[0] > 1000:
        out.append(finding("WARN", "units", f"Largest extent {ext[0]:.0f} mm - check units (metres or microns?)."))
    fits = {}
    for k, mc in MACHINES.items():
        a, b = sorted(mc["xy"], reverse=True)
        # any axis-aligned orientation that fits?
        ok = any(ext[i] <= dims[0] and ext[j] <= dims[1] and ext[l] <= dims[2]
                 for (i, j, l) in [(0, 1, 2), (1, 2, 0), (0, 2, 1)]
                 for dims in [(a, b, mc["z"]), (mc["z"], a, b), (a, mc["z"], b)])
        fits[k] = ok
    if not any(fits.values()):
        out.append(finding("FAIL", "envelope", f"Extents {np.round(ext,1).tolist()} mm do not fit any machine in any axis-aligned orientation."))
    elif not all(fits.values()):
        out.append(finding("INFO", "envelope", f"Fits: {', '.join(k for k, v in fits.items() if v)}; does not fit: "
                                               f"{', '.join(k for k, v in fits.items() if not v)}."))
    return fits, out


def facet_findings(m):
    out = []
    # angle between adjacent face normals on smooth-ish regions -> chord error proxy
    ang = m.face_adjacency_angles
    if len(ang):
        mid = ang[(ang > np.radians(3)) & (ang < np.radians(30))]
        frac = len(mid) / len(ang)
        if frac > 0.15 and np.degrees(np.median(mid)) > 12:
            out.append(finding("WARN", "faceting",
                               f"Coarse tessellation: {100*frac:.0f}% of edges bend {np.degrees(np.median(mid)):.0f} deg (median). "
                               "Curved faces will print visibly faceted - re-export with tighter chord/angle tolerance."))
    return out


# ------------------------------------------------------------------ repair
def repair(m):
    log = []
    r = m.copy()
    n0 = len(r.faces)
    r.merge_vertices()
    r.update_faces(r.nondegenerate_faces())
    r.update_faces(r.unique_faces())
    r.remove_unreferenced_vertices()
    log.append(f"merged/cleaned: {n0} -> {len(r.faces)} faces")
    trimesh.repair.fix_winding(r)
    # whole-mesh inversion only: per-shell flipping would turn internal voids into solids
    trimesh.repair.fix_inversion(r, multibody=False)
    if not r.is_watertight:
        trimesh.repair.fill_holes(r)
        log.append(f"hole fill -> watertight={r.is_watertight}")
    # union overlapping bodies via manifold3d (keeps internal voids intact)
    try:
        import manifold3d as mf
        bodies = r.split(only_watertight=True)
        solids = [b for b in bodies if b.volume > 0]
        voids = [b for b in bodies if b.volume < 0]
        if len(solids) > 1 or voids:
            def to_mf(t):
                return mf.Manifold(mf.Mesh(vert_properties=np.asarray(t.vertices, np.float32),
                                           tri_verts=np.asarray(t.faces, np.uint32)))
            acc = None
            for s in solids:
                acc = to_mf(s) if acc is None else acc + to_mf(s)
            for v in voids:
                vv = v.copy(); vv.invert()
                acc = acc - to_mf(vv)
            mm = acc.to_mesh()
            r2 = trimesh.Trimesh(vertices=mm.vert_properties[:, :3], faces=mm.tri_verts, process=True)
            if r2.is_watertight and len(r2.faces):
                log.append(f"manifold union: {len(solids)} solid shell(s), {len(voids)} void(s) -> {len(r2.split(only_watertight=True))} shell(s)")
                r = r2
    except Exception as e:
        log.append(f"manifold union skipped: {e}")
    return r, log


# ------------------------------------------------------------------ plot
def plot(m, pts, res, min_wall, min_gap, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    t = res["thickness"]; g = res["gap"]
    fig = plt.figure(figsize=(12, 4.4))
    views = [("Iso", 25, -60), ("Front (-Y)", 0, -90), ("Top (+Z)", 90, -90)]
    show_t = np.where(np.isfinite(t), t, np.nan)
    vmax = max(min_wall * 4, 1.0)
    for k, (name, el, az) in enumerate(views):
        ax = fig.add_subplot(1, 3, k + 1, projection="3d")
        sc = ax.scatter(*pts.T, c=np.clip(show_t, 0, vmax), cmap="RdYlGn", vmin=0, vmax=vmax, s=1.5, linewidths=0)
        bad = np.isfinite(g) & (g < min_gap)
        if bad.any():
            ax.scatter(*pts[bad].T, c="magenta", s=6, label=f"gap<{min_gap}")
        thin = np.isfinite(t) & (t < min_wall)
        if thin.any():
            ax.scatter(*pts[thin].T, c="red", s=6, label=f"wall<{min_wall}")
        ax.view_init(el, az); ax.set_title(name, fontsize=9)
        ax.set_box_aspect(np.maximum(m.extents, 1e-3)); ax.tick_params(labelsize=6)
        if k == 0 and (bad.any() or thin.any()):
            ax.legend(fontsize=7, loc="upper left")
    fig.colorbar(sc, ax=fig.axes, shrink=0.6, label="local wall thickness (mm)")
    fig.suptitle(title, fontsize=11)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


# ------------------------------------------------------------------ main
def check_file(f, a):
    scale = {"mm": 1.0, "in": 25.4, "m": 1000.0}[a.units]
    m = trimesh.load(f, force="mesh", process=False)
    if scale != 1.0:
        m.apply_scale(scale)
    raw = m
    m = raw.copy(); m.merge_vertices()   # weld for topology checks without altering file
    rep = dict(file=f, units=a.units, extents_mm=[round(float(x), 2) for x in m.extents],
               surface_mm2=round(float(m.area), 1),
               volume_mm3=round(float(m.volume), 2) if m.is_watertight else None, findings=[])
    info, fi = integrity(m); rep["mesh"] = info; rep["findings"] += fi
    rows, fi = shells(m, a.debris); rep["shells"] = rows; rep["findings"] += fi
    fits, fi = scale_findings(m, a.units); rep["fits"] = fits; rep["findings"] += fi
    rep["findings"] += facet_findings(m)

    probe = m
    if a.fix:
        fixed, log = repair(m)
        base = os.path.splitext(os.path.basename(f))[0]
        outp = os.path.join(os.path.dirname(a.out) or ".", f"{base}_fixed.stl")
        fixed.export(outp)
        vol0 = rep["volume_mm3"]
        rep["repair"] = dict(output=outp, log=log, watertight_after=bool(fixed.is_watertight),
                             volume_after_mm3=round(float(fixed.volume), 2) if fixed.is_watertight else None,
                             volume_before_mm3=vol0)
        if vol0 and fixed.is_watertight and abs(fixed.volume - abs(vol0)) / max(abs(vol0), 1e-9) > 0.01:
            rep["findings"].append(finding("WARN", "repair", f"Repair changed volume by {100*(fixed.volume-abs(vol0))/abs(vol0):+.2f}% "
                                                             f"- expected if overlapping bodies were unioned; inspect {outp} before use."))
        probe = fixed
    if probe.is_watertight or a.force_probe:
        pts, nrm, res = ray_probe(probe, a.samples, eps=1e-4 * max(probe.extents.max(), 1))
        stats, fi = thickness_findings(probe, pts, res, a.min_wall, a.min_gap, probe.area)
        rep["thickness"] = stats; rep["findings"] += fi
        if not a.no_plot:
            base = os.path.splitext(os.path.basename(f))[0]
            png = f"{a.out}_{base}.png"
            plot(probe, pts, res, a.min_wall, a.min_gap, png, f"{os.path.basename(f)} - wall thickness / gaps")
            rep["plot"] = png
    else:
        rep["findings"].append(finding("WARN", "thin-wall", "Thickness/gap probe skipped on an open mesh - rerun with --fix."))
    rep["status"] = max((f_["level"] for f_ in rep["findings"]), key=lambda l: SEV[l], default="PASS")
    if rep["status"] == "INFO":
        rep["status"] = "PASS"
    return rep


def to_md(reps, a):
    icon = {"PASS": "✅", "INFO": "ℹ️", "WARN": "⚠️", "FAIL": "❌"}
    md = [f"# STL pre-flight", "", f"min wall {a.min_wall} mm · min gap {a.min_gap} mm · samples {a.samples} · units {a.units}", ""]
    for r in reps:
        md += [f"## {icon[r['status']]} {os.path.basename(r['file'])} — {r['status']}", "",
               f"Extents {r['extents_mm']} mm · volume {r['volume_mm3']} mm³ · {r['mesh']['triangles']:,} triangles · "
               f"fits {', '.join(k for k, v in r['fits'].items() if v) or 'none'}", ""]
        order = sorted(r["findings"], key=lambda x: -SEV[x["level"]])
        md += [f"- {icon[x['level']]} **{x['check']}** — {x['msg']}" for x in order]
        if "repair" in r:
            md += ["", f"Repair → `{r['repair']['output']}` (watertight {r['repair']['watertight_after']}, "
                       f"volume {r['repair']['volume_before_mm3']} → {r['repair']['volume_after_mm3']} mm³)"]
            md += [f"  - {l}" for l in r["repair"]["log"]]
        md.append("")
    md.append("_Decision aid only - final fix, wall-thickness and build checks stay in Magics._")
    return "\n".join(md)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--units", default="mm", choices=["mm", "in", "m"])
    ap.add_argument("--min-wall", type=float, default=0.4, help="flag walls thinner than this, mm (default 0.4)")
    ap.add_argument("--min-gap", type=float, default=0.3, help="flag facing gaps narrower than this, mm (default 0.3)")
    ap.add_argument("--debris", type=float, default=0.01, help="loose shells smaller than this mm3 are debris")
    ap.add_argument("--samples", type=int, default=20000, help="surface samples for ray probes")
    ap.add_argument("--fix", action="store_true", help="write <part>_fixed.stl (original untouched)")
    ap.add_argument("--force-probe", action="store_true", help="probe thickness even on open meshes")
    ap.add_argument("--no-plot", action="store_true")
    ap.add_argument("--out", default="preflight")
    a = ap.parse_args(argv)
    reps = [check_file(f, a) for f in a.files]
    with open(a.out + ".json", "w") as fh:
        json.dump(reps, fh, indent=2, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    md = to_md(reps, a)
    open(a.out + ".md", "w", encoding="utf-8").write(md)
    print(md)
    sys.exit(max(SEV[r["status"]] for r in reps))


if __name__ == "__main__":
    main()
