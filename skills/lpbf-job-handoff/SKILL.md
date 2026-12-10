---
name: "lpbf-job-handoff"
description: "Take a planned LPBF plate through Magics to a machine job for the EOS M290 (EOSPRINT), EOS M280 (PSW 3.x) or Renishaw AM250 (QuantAM/.mtt) - step checklist, pre-flight review, and optional supervised driving of Magics/EOSPRINT on the user's PC."
---

# LPBF job handoff: Magics → machine job → pre-flight

Use after a plate is planned (see `lpbf-build-prep`), or when the user wants to review a job before it goes to a machine.

## Hard rule
Claude never starts a build. Starting a build always goes to the operator at the machine: plate install, powder level, inerting/O2, laser check, and job start. Claude may prepare files, review them, and write the checklist.

## Route by machine (confirm against the user's licenses and versions)
- **EOS M290:** Magics (fix, orient, support, nest) → export STL parts plus support STLs (or a Magics EOS Build Processor job, if licensed) → EOSPRINT: import, assign material set / exposure types per part, check the exposure order and gas-flow-aware layout, slice → job file (.openjz) → send to the machine (network/EOSCONNECT, or USB).
- **EOS M280 (runs PSW 3.x, not EOSPRINT):** Magics with the EOS build processor / RP Tools → sliced job (.sli/.cli) → transfer to the machine PC → assign the PSW parameter set (or ParameterEditor settings) at the machine. EOSPRINT/EOSCONNECT steps don't apply to this machine.
- **Renishaw AM250:** Magics with the Renishaw Build Processor, or QuantAM → assign the material parameter file and supports → .mtt build file → transfer to the machine.

## Magics checklist (all machines)
1. Import at the correct units. Run the Fix Wizard until there are zero bad edges, flipped triangles, shells or holes. Check wall thickness against about 2x the spot size.
2. Apply the orientation from the plan. Translate parts to plate-centred XY. Apply Z-rotation off the recoater.
3. Set the support offset: Z lift of at least 5 mm for bandsaw removal. Generate supports with the per-part strategy from the plan. Check that no unsupported islands remain (Magics "unsupported regions" / build-time simulation if licensed).
4. Collision check (parts and supports, min spacing). Confirm everything is inside the plate envelope minus margins.
5. Labels / serials if required (Magics labeling or SDK script).
6. Save the .magics project with a versioned name: `MACHINE_MATERIAL_YYYYMMDD_buildname_vNN`.

## Pre-flight review (Claude does this from screenshots, exported files, or the user's description)
- Correct machine, material set and layer thickness. Material set matches the powder actually in the machine.
- Total height ≤ envelope minus plate thickness. Layer count and estimated time are sane.
- Support standoff ≥ 5 mm everywhere (bandsaw), and supports stiff enough for sawing. A stress-relief step is planned before removal.
- Exposure/parameter assignment per part: core, contour, up/downskin and support exposures are all present. Supports use the support exposure.
- Recoater risk (M290 and M280: travels right → left): no thin walls parallel to the blade, no large cross-section jumps, and tall parts are placed safely.
- Gas flow (M290 and M280: front → back): no parts directly downstream of large spatter producers. Exposure order runs back-to-front, downstream first (EOSPRINT sorting on the M290, PSW part order on the M280). Hatch direction runs against the flow (EOS default).
- Witness coupons placed if needed. Build and coupon map saved for traceability.
- Job filename, revision and notes recorded in the build log.

## Supervised driving of Magics / EOSPRINT on the user's Windows PC (optional)
If the user asks Claude to operate the software, use the computer-use tools (read the computer-use skill first). Then:
- Work step by step with a screenshot after each major action.
- Pause for the user before support generation, before slicing/export, and before any file is sent to a machine or shared folder.
- Never touch machine-control software, interlocks or EOSCONNECT start commands.
- Never edit locked/standard parameter sets.
- If the GUI layout differs from what's expected, stop and ask rather than guessing clicks.

## Scripted route (when licensed)
- **Magics AM Workflow Scripting / Magics SDK (Python):** automate import, fix, orientation, support and labeling from the plan JSON.
- **EOSPRINT SDK / Parameter API (higher EOS software tier):** generate the job from parts plus a material set.
- **EOSCONNECT Web API:** upload tasks and monitor jobs (Swagger at https://<machine-ip>/gui/webapi/swagger).
Write these scripts against the user's installed SDK docs. Don't invent API calls. Ask the user to point to the SDK documentation/examples folder on their PC.

## Deliverable
Give a numbered checklist for this specific job with machine-specific steps filled in, plus a pass/flag table for the pre-flight items. Unresolved flags go at the top.