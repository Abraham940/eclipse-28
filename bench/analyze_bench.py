#!/usr/bin/env python3
"""Turn bench measurements into measured-versus-predicted results.

    python bench/analyze_bench.py [bench/data/measurements.csv]

The CSV has one row per operating point:
    vin_v, iin_a, vout_v, iout_a, t_q1_c, note
Rows with empty measurement fields are skipped, so you can fill the
template in as you go.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from eclipse28 import style  # noqa: E402
from eclipse28.losses import operating_point  # noqa: E402


def load(path: Path) -> list[dict]:
    rows = []
    with path.open() as fh:
        for r in csv.DictReader(fh):
            try:
                vin, iin = float(r["vin_v"]), float(r["iin_a"])
                vout, iout = float(r["vout_v"]), float(r["iout_a"])
            except (ValueError, KeyError):
                continue
            rows.append(dict(vin=vin, iin=iin, vout=vout, iout=iout,
                             eff=vout * iout / (vin * iin),
                             t_q1=float(r["t_q1_c"]) if r.get("t_q1_c") else None,
                             note=r.get("note", "")))
    return rows


def compare(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        op = operating_point(r["vin"], r["iout"])
        out.append(dict(r, eff_model=op.efficiency, delta_pts=100 * (r["eff"] - op.efficiency),
                        tj_model=op.tj_hs))
    return out


def plot(results: list[dict], path: Path):
    import matplotlib.pyplot as plt
    import numpy as np
    style.apply()
    fig, ax = plt.subplots(figsize=(7.5, 4.0))
    vins = sorted({round(r["vin"]) for r in results})
    for i, v in enumerate(vins):
        loads = np.linspace(0.75, 5.0, 30)
        ax.plot(loads, [operating_point(v, x).efficiency * 100 for x in loads],
                color=style.SERIES[i], lw=1.5)
        pts = [r for r in results if round(r["vin"]) == v]
        ax.plot([p["iout"] for p in pts], [p["eff"] * 100 for p in pts], "o",
                color=style.SERIES[i], ms=8, mec="white", mew=1.5)
        ax.text(5.08, operating_point(v, 5.0).efficiency * 100, f"{v} V", va="center", fontsize=9)
    ax.set_xlabel("Output current (A)")
    ax.set_ylabel("Efficiency (%)")
    ax.set_title("Measured vs predicted efficiency")
    style.subtitle(ax, "Lines: loss model. Dots: bench measurements")
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data" / "measurements.csv"
    rows = load(path)
    if not rows:
        print(f"no complete rows in {path} yet; fill in the measurement columns first")
        return 0
    results = compare(rows)
    print(f"{'VIN':>5} {'IOUT':>5} {'measured':>9} {'model':>7} {'delta':>7}")
    for r in results:
        print(f"{r['vin']:5.1f} {r['iout']:5.2f} {r['eff'] * 100:8.2f}% {r['eff_model'] * 100:6.2f}% "
              f"{r['delta_pts']:+6.2f}")
    out = HERE.parent / "docs" / "img" / "bench_vs_model.png"
    plot(results, out)
    print(f"wrote {out.relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
