# pack-lpbf

A jig pack for metal laser powder bed fusion on the EOS M290, EOS M280 and Renishaw AM250.

- `skills/`: four skills, in the order a part goes through them.
  - `lpbf-stl-preflight`: is the mesh sane (integrity, units, envelope, thin walls, fusing gaps, trapped powder), with optional repair to a new file.
  - `lpbf-build-prep`: orientation, supports, nesting and a rough build time.
  - `lpbf-parameter-development`: energy density, continuous scan against modulated point scan, DoE.
  - `lpbf-job-handoff`: Magics to an EOSPRINT, PSW or QuantAM job, and the pre-flight review. Claude never starts a build.
- `python/lpbf_pack/`: `preflight`, `buildprep` and `params`, the scripts the skills used to carry inline.
- `bin/lpbf-tools`: `preflight`, `buildprep`, `params`.

Every output is a decision aid. Magics, EOSPRINT, PSW and QuantAM stay the final check.

`tests/reference/` holds the scripts as the skills carried them (see `SOURCE`). A test holds the pack's code
equal to them, apart from `main()` taking its arguments. The other tests run the tools on made-up parts.

Install: `pip install -r requirements.txt`. Test: `python3 -m unittest discover -s tests -t .`
