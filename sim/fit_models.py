#!/usr/bin/env python3
"""Check the VDMOS models in sim/models.lib against the datasheets.

Runs the same two tests a datasheet uses:
  * gate charge: constant 1 mA into the gate, drain clamped to 30 V through
    a current source at the datasheet test current. Qgd is the gate charge
    spent while VDS falls; Qg(10 V) is the charge to reach 10 V.
  * RDS(on): 50 mV across the channel at the gate drive this design uses.

    python sim/fit_models.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from eclipse28.parts import CSD18537NQ5A, CSD18563Q5A  # noqa: E402

CASES = [
    # model name, datasheet part, test current, gate drive used in this design
    ("CSD18537NQ5A", CSD18537NQ5A, 12.0, 7.0),
    ("CSD18563Q5A", CSD18563Q5A, 18.0, 7.5),
]


def _run(deck: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy(HERE / "models.lib", tmp / "models.lib")
        (tmp / "t.cir").write_text(deck)
        p = subprocess.run(["ngspice", "-b", "t.cir"], cwd=tmp, capture_output=True, text=True,
                           timeout=120)
        return p.stdout + p.stderr


def gate_charge(model: str, i_test: float) -> tuple[float, float]:
    log = _run(f"""* gate charge
.include models.lib
.model DCL D(Is=1e-14 n=1)
Vdd vdd 0 30
Id vdd d DC {i_test}
Dcl d vdd DCL
M1 d g 0 {model}
Rgg g 0 1G
Ig 0 g PULSE(0 1m 1u 1n 1n 100u 200u)
.options method=gear reltol=1e-3
.tran 5n 30u 0 5n
.control
run
meas tran t1 when v(d)=29 fall=1
meas tran t2 when v(d)=1 fall=1
meas tran tq when v(g)=10 rise=1
.endc
.end
""")
    m = {k: float(v) for k, v in re.findall(r"^(t1|t2|tq)\s+=\s+([-+0-9.eE]+)", log, re.M)}
    missing = [k for k in ("t1", "t2", "tq") if k not in m]
    if missing:
        raise RuntimeError(f"{model}: ngspice did not report {', '.join(missing)}. Its output ended:\n{log[-1800:]}")
    return (m["t2"] - m["t1"]) * 1e-3, (m["tq"] - 1e-6) * 1e-3


def rds(model: str, vgs: float) -> float:
    log = _run(f"""* rds
.include models.lib
M1 d g 0 {model}
Vg g 0 {vgs}
Vd d 0 0.05
.control
op
let r = 0.05/(-i(Vd))
print r
.endc
.end
""")
    return float(re.search(r"^r\s+=\s+([-+0-9.eE]+)", log, re.M).group(1))


def check() -> list[dict]:
    rows = []
    for model, part, i_test, vgs in CASES:
        qgd, qg = gate_charge(model, i_test)
        r = rds(model, vgs)
        rows.append(dict(model=model, qgd=qgd, qgd_ds=part.qgd, qg10=qg, qg10_ds=part.qg_10v,
                         rds=r, rds_ds=part.rds(vgs), vgs=vgs))
    return rows


def main() -> int:
    if not shutil.which("ngspice"):
        print("ngspice not found")
        return 2
    ok = True
    for r in check():
        for key, ds in (("qgd", "qgd_ds"), ("qg10", "qg10_ds"), ("rds", "rds_ds")):
            err = r[key] / r[ds] - 1
            passed = abs(err) < 0.06
            ok &= passed
            line = f"{r['model']:14s} {key:5s} model {r[key]:.3e}  datasheet {r[ds]:.3e}  ({err * 100:+.1f} %)"
            print(line)
            if not passed and os.environ.get("GITHUB_ACTIONS"):
                print(f"::error title=Model out of 6 % tolerance::{line}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
