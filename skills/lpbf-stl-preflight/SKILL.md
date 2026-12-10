---
name: "lpbf-stl-preflight"
description: "Free mesh pre-flight for metal LPBF parts (EOS M290/M280, Renishaw AM250) - integrity, units, envelope, thin walls, fusing gaps, trapped powder, optional repair - run before lpbf-build-prep and Magics."
---

# LPBF STL pre-flight (free: trimesh + manifold3d)

Use when the user hands over STL/OBJ/3MF parts (or STEP to tessellate per `lpbf-build-prep` step 1) and before orientation/nesting work. It answers "is this mesh sane to plan a build with?" and can write a repaired copy. It is a decision aid; Magics Fix Wizard and wall-thickness analysis remain the final check before EOSPRINT / PSW / QuantAM.

## 1. Run
Run it from `bin/lpbf-tools` in pack-lpbf (the pinned tag's checkout):
```
pip install --break-system-packages trimesh rtree scipy manifold3d matplotlib networkx
lpbf-tools preflight part1.stl part2.stl --out preflight            # check only
lpbf-tools preflight part.stl --fix --out preflight                  # also writes part_fixed.stl
```
Flags: `--units in|m` (inch/metre exports), `--min-wall` (default 0.4 mm), `--min-gap` (default 0.3 mm), `--samples` (ray-probe density, default 20000; raise for fine features), `--no-plot`, `--force-probe` (probe an open mesh anyway).
Exit code 0 PASS / 1 WARN / 2 FAIL. Outputs `<out>.md`, `<out>.json`, and `<out>_<part>.png` thickness heat maps (red = wall below limit, magenta = gap below limit). Look at each PNG before reporting.

## 2. Thresholds (adjust per machine and material set; ask if the user has house values)
- Min wall: ~0.4 mm default for 316L on the M290 (100 um spot, 40 um layers). The AM250 (~70 um spot) can go a little finer; the M280 depends on its focus setting. Walls below ~2x spot or 3-4 hatch spacings may not form or will lose dimension.
- Min gap: ~0.3 mm default. Narrower facing gaps (slots, clearances, print-in-place, thread roots) sinter shut. For functional clearances prefer >= 0.4-0.5 mm.
- Faceting warning means the CAD export tolerance was too coarse; re-export (chord ~0.01 mm, angle ~0.2 rad) rather than smoothing the mesh.

## 3. Interpreting and fixing
- **watertight / non-manifold / winding / normals - FAIL**: run `--fix` (weld, drop degenerate/duplicate faces, fix winding, fix whole-mesh inversion, fill holes, union overlapping solids). Re-run pre-flight on `*_fixed.stl`; it must PASS integrity. If hole filling patched a large opening, say so - a flat cap may not match design intent; prefer re-exporting from CAD.
- **overlap - WARN**: overlapping solids double-expose the overlap. `--fix` unions them; the volume drop reported is expected and equals the overlap.
- **trapped-powder - FAIL**: an enclosed internal void. Repair deliberately never fills or opens voids - that is a design decision. Ask: intentional (e.g. powder damping) or needs drain holes (location relative to build orientation and depowdering access)?
- **thin-wall / narrow-gap**: report the location (XYZ centroid in the part's own coordinates) and the PNG. Suggest thickening, a different machine, or orientation that keeps the feature vertical. Never thicken or edit geometry silently.
- **units**: a part that looks tiny in mm was usually exported in inches - confirm, then rerun with `--units in` and carry that flag into `lpbf-tools buildprep`.
- **envelope**: tells which machines can hold the part in an axis-aligned orientation; tilted orientations are evaluated later in build prep.
- Repaired files are always new `*_fixed.stl` files; never overwrite the user's original.

## 4. Deliver
Give a short pass/warn/fail table per part, unresolved FAILs first, with the heat-map PNG for anything flagged. Then continue to `lpbf-build-prep` with the clean (or fixed) STLs and carry over the `--units` value and any feature notes (thin walls, critical clearances) as critical features for orientation. Label everything as a pre-check, not a validated build file.
