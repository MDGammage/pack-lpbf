---
name: "lpbf-parameter-development"
description: "Develop or tune metal LPBF process parameters on the EOS M290/M280 (P, v, hatch) and Renishaw AM250 (P, point distance, exposure time) - energy-density math, DoE design, and analysis of density/porosity results."
---

# LPBF parameter development (EOS continuous vs Renishaw modulated)

Use when the user wants to start a new material, tune an existing set (density, surface, speed, up/downskin, contours), translate parameters between machines, or analyse coupon results.

## Ground rules
- **Start from a known set.** Begin from the EOS or Renishaw material set, or a published set for the same alloy and layer thickness. Move a few variables at a time.
- **Energy density is a bounding tool, not a predictor.** E_v = P/(v·h·t) is useful for bounding a DoE. Equal E_v can give keyhole porosity (high P, low v) or lack-of-fusion (high v, wide hatch). Judge results by porosity type and density, not by E_v.
- **Separate regions.** Treat core (inskin), contour, upskin, downskin and support exposures as separate parameter groups. Change one group per DoE unless the user asks otherwise.
- **Check the lock.** Locked EOS standard sets (PPP) can't be edited. Editing needs an open/developer license (EOS ParameterEditor, or PSW developer access on the M280). Ask what each machine allows before proposing edits.
- **Record everything.** Log machine, laser hours or last power calibration, powder lot and reuse count, O2 level, gas, and recoater blade, for every DoE. Re-measure laser power before a parameter study.

## Machine scan models
- **EOS M290 / M280 (continuous wave):** P (W), scan speed v (mm/s), hatch h (mm), layer t (mm). Also stripe width / overlap, hatch rotation (EOS default 67 deg), and beam offset. M280 focus is variable (100-500 um), so the focus setting must match the set. M290 is ~100 um fixed (FDR optics optional).
- **Renishaw AM250 (modulated):** P, point distance pd (um), exposure time et (us), hatch, layer. Effective speed is v_eff = pd / (et + point delay). The delay between points (jump and settle, ~10-20 us) is machine and firmware dependent. Confirm it with Renishaw or measure it, and state the value assumed. The duty cycle et/(et+delay) lowers the time-averaged power, so report E_v both raw and duty-corrected.
- **Translating between machines:** match melt-pool regime, not E_v. Keep linear energy P/v and P/sqrt(v·spot) in the same range, and keep hatch at roughly 0.8-1.5x the melt-pool width. Expect a fresh DoE on the target machine anyway.

## DoE workflow
1. **Define the response.** Typical responses: Archimedes or CT density, porosity type (optical micrograph: spherical = keyhole, irregular = LoF), Ra on up/down/side skins, and build rate.
2. **Bound the window** around the baseline: power ±10-15%, speed ±15-25%, hatch 2-3 levels. Use `lpbf-tools params doe` to tabulate E_v and catch extreme corners.
3. **Lay out the plate.** Use 10x10x10 mm cubes (or 10 mm cubes on 3 mm supports) for density. For a quick melt-pool screen, add single tracks on a solid substrate. Randomize positions, and keep the same gas-flow position for replicates. Use `lpbf-build-prep` for nesting. Label coupons by engraving or by position map.
4. **Choose the design.** Full factorial for ≤3 factors at 3 levels. Box-Behnken or CCD for response surfaces. Use a definitive screening design when there are many factors.
5. **Analyse.** Fit density vs (P, v, h). Plot a P-v process map with keyhole and LoF boundaries. Pick the optimum inside the plateau, not on its edge. Confirm with replicates and tensile coupons before release.
6. **Write up the result** as a parameter-sheet delta from the baseline set: what changed, why, and the evidence.

Python (pandas/statsmodels/matplotlib) is fine for fitting and plots. Show the process map.

## Tool: lpbf-tools params
Run it from `bin/lpbf-tools` in pack-lpbf (the pinned tag's checkout), e.g.:
```
lpbf-tools params energy --machine EOS --P 285 --v 960 --h 0.11 --t 0.04
lpbf-tools params doe --machine AM250 --P 180,200 --pd 65,75,85 --et 60,80,100 --delay 10 --h 0.11 --t 0.05 --spot 0.07 --out doe.csv
```
