#!/usr/bin/env python3
"""
am_params.py - LPBF parameter math + DoE generator for EOS (CW scan) and Renishaw (modulated point) machines.

Volumetric energy density  E_v = P / (v * h * t)            [J/mm^3]
  P laser power W, v scan speed mm/s, h hatch mm, t layer mm
Renishaw modulated laser:  v_eff = point_distance / (exposure_time + point_delay)
  (point_delay ~ the jump/settle time between points; machine/firmware dependent - measure or ask Renishaw.)

Usage
  python am_params.py energy --machine EOS --P 285 --v 960 --h 0.11 --t 0.04
  python am_params.py energy --machine AM250 --P 200 --pd 75 --et 80 --delay 10 --h 0.11 --t 0.05
  python am_params.py doe --machine EOS --P 250,285,320 --v 800,960,1120 --h 0.11 --t 0.04 --out doe.csv
  python am_params.py doe --machine AM250 --P 180,200 --pd 65,75,85 --et 60,80,100 --delay 10 --h 0.11 --t 0.05

Energy density alone does NOT predict quality (keyhole vs lack-of-fusion differ at equal E_v).
Use it to bound a DoE, then judge by density/porosity type, not by E_v.
"""
import argparse, csv, itertools, sys

def v_eff(pd_um, et_us, delay_us):
    return (pd_um / 1000.0) / ((et_us + delay_us) * 1e-6)  # mm/s

def ev(P, v, h, t):
    return P / (v * h * t)

def lists(s):
    return [float(x) for x in str(s).split(",")]

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["energy", "doe"])
    ap.add_argument("--machine", default="EOS", choices=["EOS", "AM250"])
    ap.add_argument("--P", required=True); ap.add_argument("--v")
    ap.add_argument("--pd", help="point distance um (Renishaw)"); ap.add_argument("--et", help="exposure time us (Renishaw)")
    ap.add_argument("--delay", type=float, default=10.0, help="point delay us (Renishaw, default 10 - verify)")
    ap.add_argument("--h", required=True, help="hatch mm"); ap.add_argument("--t", required=True, help="layer mm")
    ap.add_argument("--spot", type=float, default=None, help="spot dia mm (adds h/spot overlap check)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    rows = []
    if a.machine == "EOS":
        if not a.v: sys.exit("--v required for EOS")
        combos = itertools.product(lists(a.P), lists(a.v), lists(a.h), lists(a.t))
        for P, v, h, t in combos:
            rows.append(dict(P_W=P, v_mm_s=v, hatch_mm=h, layer_mm=t, Ev_J_mm3=round(ev(P, v, h, t), 1),
                             El_J_mm=round(P / v, 4)))
    else:
        if not (a.pd and a.et): sys.exit("--pd and --et required for AM250")
        combos = itertools.product(lists(a.P), lists(a.pd), lists(a.et), lists(a.h), lists(a.t))
        for P, pd, et, h, t in combos:
            v = v_eff(pd, et, a.delay)
            duty = et / (et + a.delay)
            rows.append(dict(P_W=P, point_dist_um=pd, exposure_us=et, v_eff_mm_s=round(v, 1), duty=round(duty, 3),
                             hatch_mm=h, layer_mm=t, Ev_J_mm3=round(ev(P, v, h, t), 1),
                             Ev_dutycorr_J_mm3=round(ev(P * duty, v, h, t), 1)))
    for i, r in enumerate(rows, 1):
        r["id"] = f"S{i:02d}"
        if a.spot: r["hatch_over_spot"] = round(float(r["hatch_mm"]) / a.spot, 2)
    keys = ["id"] + [k for k in rows[0] if k != "id"]
    if a.out:
        with open(a.out, "w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=keys); wr.writeheader(); wr.writerows(rows)
    print(",".join(keys))
    for r in rows:
        print(",".join(str(r[k]) for k in keys))

if __name__ == "__main__":
    main()
