import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fit_models as f

real = f._run
VARIANTS = {
    "as-is": lambda d: d,
    "trap": lambda d: d.replace("method=gear ", ""),
    "diode-rs": lambda d: d.replace("n=1)", "n=1 rs=10m)"),
    "diode-cjo": lambda d: d.replace("n=1)", "n=1 cjo=10p)"),
    "cshunt": lambda d: d.replace("reltol=1e-3", "reltol=1e-3 cshunt=1e-13"),
    "rshunt": lambda d: d.replace("reltol=1e-3", "reltol=1e-3 rshunt=1e12"),
}
out = []
for name, edit in VARIANTS.items():
    f._run = lambda deck, edit=edit: real(edit(deck))
    try:
        rows = f.check()
        out.append(name + ": " + "; ".join(f"qgd {r['qgd']*1e9:.3f} qg {r['qg10']*1e9:.3f} rds {r['rds']*1e3:.3f}" for r in rows))
    except Exception as e:
        out.append(name + ": FAILED " + str(e).split(".")[0])
print("::error title=variants::" + "%0A".join(out))
