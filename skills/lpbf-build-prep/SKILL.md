---
name: "lpbf-build-prep"
description: "Plan metal LPBF build plates for the lab's EOS M290, EOS M280 and Renishaw AM250 - orientation, supports, nesting and build time from STL/CAD before work in Magics, EOSPRINT or QuantAM."
---

# LPBF build-plate prep (EOS M290 / EOS M280 / Renishaw AM250)

Use when the user gives parts (STL/3MF/OBJ, or STEP they can export to STL) and wants a plate planned: which orientation, where supports go, how many fit, which machine, how long. The output is a recommendation the user executes in Magics (or that a later Magics SDK script executes). Never present it as a validated build file.

## 1. Gather inputs (ask only for what's missing)
- Parts and quantities; material and material set / parameter set name; layer thickness.
- Which machine, or "pick one" (see machine table).
- Critical features: sealing faces, threads, datum surfaces, cosmetic faces, internal channels. These change orientation choice more than any score.
- Post-processing: wire EDM or bandsaw off plate? HIP/heat treat? Machining stock? Support removal access?
- STEP is fine: tessellate it here with OpenCASCADE (gmsh may fail on missing GL libraries):
  ```python
  # pip install --break-system-packages cadquery-ocp
  from OCP.STEPControl import STEPControl_Reader
  from OCP.BRepMesh import BRepMesh_IncrementalMesh
  from OCP.StlAPI import StlAPI_Writer
  r = STEPControl_Reader(); r.ReadFile("part.stp"); r.TransferRoots(); shp = r.OneShape()
  BRepMesh_IncrementalMesh(shp, 0.01, False, 0.2, True)   # 0.01 mm chord, 0.2 rad angle
  StlAPI_Writer().Write(shp, "part.stl")                    # output is in mm even if the STEP was inches
  ```
  Then check the extents, watertightness and volume. Render a couple of sections with matplotlib, and look at them so you know what the part is (gear, bracket, manifold...) before judging orientation.

## 2. Machine table (verify against the actual machine; these are data-sheet values)
| | EOS M 290 | EOS(INT) M 280 | Renishaw AM250 |
|---|---|---|---|
| Build envelope | 250 x 250 x 325 mm incl. plate | 250 x 250 x 325 mm incl. plate | 250 x 250 x 300 mm (Z ext. to 360 on some) |
| Laser | 1 x 400 W Yb fiber, ~100 um focus, up to 7 m/s | 200 or 400 W Yb fiber, variable focus 100-500 um | 200 W (some 400 W) modulated fiber, ~70 um spot |
| Scan model | continuous (P, v, hatch) | continuous (P, v, hatch) | point-and-dwell (P, point distance, exposure time) |
| Atmosphere | Ar or N2 | Ar or N2 | vacuum purge then Ar |
| Build software | EOSPRINT 2.x | PSW 3.x (jobs built via Magics EOS build processor / RP Tools) | QuantAM or Magics Renishaw Build Processor (.mtt) |
| Layers | 20-80 um typical | 20-80 um typical | 20-100 um, 30-60 common |

**Lab house rules - fill in once and keep updated** (if blank, ask the user, and treat defaults as assumptions):
- **Part removal: bandsaw (no wire EDM).** Minimum support standoff is 5 mm, and the saw cuts at about 2-3 mm above the plate. Supports are solid or block with fragmented/perforated top contact, stiff enough for side load from the saw. Stress-relieve on the plate before sawing, especially thin or long parts that will spring. Feed the blade along each part's long axis so parts release progressively.
- **EOS M290 and M280** (viewed from the front/door): recoater travels right → left; gas flows front → back. Long parts: long axis about 10-15° off the recoater travel so the blade meets narrow ends first. Parts stacked front-to-back are downstream of each other, so expose back-to-front (downstream first). On the M290, check EOSPRINT gas-flow exposure sorting or set the order manually. On the M280, set the part/exposure order in PSW.
- **M290 material:** 316L in use. The 40 um set has a 3.7 mm3/s volume rate per the EOS data sheet; the 20 um (Surface) set is about 2 mm3/s. Prefer 20 um when fine features or downskin finish are critical.
- **EOS M280:** runs PSW 3.x.
- Still to confirm (ask, and treat defaults as assumptions): plate thickness per machine (M290 __ mm, M280 __ mm, AM250 __ mm); AM250 recoater and gas-flow directions; recoater blade type per machine; standard part spacing (default 6 mm) and edge margin (default 5 mm); AM250 point delay.

## 3. Run the analysis
Run it from `bin/lpbf-tools` in pack-lpbf (the pinned tag's checkout):
```
pip install --break-system-packages trimesh shapely rtree scipy manifold3d networkx
lpbf-tools buildprep part1.stl part2.stl --machine M290 --qty 4,2 --layer 40 --overhang 45 --vol-rate <from material data sheet> --out report
```
Key flags: `--samples` (orientation search density, default 150), `--top`, `--spacing`, `--margin`, `--zrot` (default 10 deg off the recoater), `--plate-thk`, `--recoat` (s/layer), `--units in` for inch STLs, `--weights overhang=..,support=..,height=..,layer=..,footprint=..`.
The script ranks orientations (lower score is better), shelf-nests the best orientation of every copy, and estimates time. Use `report.json` for follow-up math.

## 4. Turn numbers into engineering judgment
The score is a starting point. Override it with these rules and say why:
- **Ask which features are critical, then score where the overhangs land, not just their total area.** Split the mesh faces into critical and non-critical groups, for example by radius from a gear's arc centre or by a bounding region, and report the downskin and supported area for each group. The script's top-ranked orientation can be support-free yet put a downskin on every tooth flank. Sweep a small grid of rotations, such as roll about the long axis in 5° steps, and pick the one that keeps critical faces vertical or upskin with no supports.
- **Critical faces up or vertical**: downskin surfaces are rough and support-scarred. Keep sealing, datum, gear-flank and locating faces off downskin. A face sitting exactly at 45° builds unsupported in 316L but is rougher, so flag it for gauge-check or touch-up.
- **Overhang**: about 45 deg from the plate is the usual self-supporting limit. Ti64 and IN718 are often fine to about 40 deg; AlSi10Mg and Cu alloys need more support. Supports are also needed on flat ceilings, and on holes over about 6-8 mm diameter unless they are teardrop or diamond shaped.
- **Recoater**: avoid long thin walls parallel to the blade and abrupt jumps in cross-section area (the report's `max_layer_area`). Rotate parts 5-15 deg off the blade. Put tall, thin parts where a crash won't take neighbors out. Order rows so the blade meets low or robust features first.
- **Heat and stress**: large flat areas on the plate curl and peel. Use block supports with at least the 5 mm bandsaw standoff. Thin bands (under ~3 mm) more than ~100 mm long curl: anchor them along their full length and stress-relieve before removal. Very thin walls next to massive sections distort.
- **Gas flow**: don't stack parts in line along the flow direction (spatter lands downstream). EOS scans against the flow; confirm per machine.
- **Powder removal**: internal channels need a drain path in the build orientation. No trapped powder volumes.
- **Machine choice**: fine features or small parts → AM250 (70 um spot) or M290. Productivity on a 400 W material set → M290. Use the M280 for materials and sets it is licensed for, and for parameter-editor research if its PSW allows.
- **Test coupons**: if the build is for qualification or research, add tensile, density and witness coupons in the free space, at the same orientations as the critical features.

## 5. Support plan (for Magics)
For each part, give:
- Which surfaces get supports, and the type: block/lattice for large areas, point/cone for small or easy-to-remove areas, contour or web for edges, gusset for overhanging walls.
- Support height off the plate (5 mm minimum for the bandsaw, more where the underside rises), plus any teeth / fragmentation for removal.
- Surfaces to keep support-free, and features to redesign (chamfer, teardrop, self-supporting angle) instead of supporting.

## 6. Deliver
Report in this order:
1. Recommended machine.
2. Per-part orientation, as a rotation the user can type into Magics. For up vector u, give rotation angles about X/Y that bring u to +Z. Compute them; don't guess.
3. Support plan.
4. Plate layout table (plate-centred XY) with exposure order. Draw a PNG of the plate with the recoater and gas-flow arrows, and check that no parts overlap and everything sits inside the margin.
5. Height, layers and rough time, with the volume-rate source stated.
6. Risks and open questions.

Then offer the job-handoff checklist (the `lpbf-job-handoff` skill if installed). Label every estimate as an estimate.
