#!/usr/bin/env python3
"""Generate the analysis figures and docs/results.json.

    python -m eclipse28.report

Everything quoted in README.md and docs/DESIGN.md comes out of this script
(and sim/run_sim.py for the SPICE results), so the docs cannot drift from the
calculations.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import style
from .compensation import (FREQ, compensator_response, design as comp_design, loop_gain,
                           margins, nominal_plant, plant_response, robustness)
from .design import derating_table, size
from .losses import operating_point
from .parts import CANDIDATES, CHOSEN, LM5145
from .spec import SPEC

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "img"

GROUPS = {
    "HS conduction": ["HS conduction"],
    "HS switching": ["HS switching on", "HS switching off"],
    "LS conduction, dead time, Qrr": ["LS conduction", "LS dead time", "LS reverse recovery"],
    "Coss": ["HS+LS Coss"],
    "Gate drive + controller": ["Gate drive (from VIN)", "Controller quiescent"],
    "Inductor": ["Inductor DCR", "Inductor core (est.)"],
    "Capacitors + PCB": ["Input caps ESR", "Output caps ESR", "PCB copper"],
}


def grouped(op):
    return {g: sum(op.losses[k] for k in keys) for g, keys in GROUPS.items()}


def fig_efficiency(path):
    import matplotlib.pyplot as plt
    loads = np.linspace(0.75, 5.0, 40)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for i, vin in enumerate((SPEC.vin_min, SPEC.vin_nom, SPEC.vin_max)):
        eff = [operating_point(vin, x).efficiency * 100 for x in loads]
        ax.plot(loads, eff, color=style.SERIES[i])
        ax.text(loads[-1] + 0.06, eff[-1], f"{vin:g} V", color=style.INK, va="center", fontsize=9)
    ax.axhline(SPEC.eff_target_full_nom * 100, color=style.INK2, lw=1, ls=(0, (4, 3)))
    ax.text(0.8, SPEC.eff_target_full_nom * 100 + 0.15, "target 92 % at 28 V, 5 A",
            color=style.INK2, fontsize=8.5)
    ax.set_xlim(0.7, 5.6)
    ax.set_xlabel("Output current (A)")
    ax.set_ylabel("Efficiency (%)")
    ax.set_title("Predicted efficiency, 5 V output")
    style.subtitle(ax, "Loss model with self-heating, 60 C board, typical datasheet values")
    fig.savefig(path)
    plt.close(fig)


def fig_breakdown(path):
    import matplotlib.pyplot as plt
    vins = (SPEC.vin_min, SPEC.vin_nom, SPEC.vin_max)
    ops = [operating_point(v, SPEC.iout_max) for v in vins]
    data = [grouped(op) for op in ops]
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    x = np.arange(len(vins))
    bottom = np.zeros(len(vins))
    for i, g in enumerate(GROUPS):
        vals = np.array([d[g] for d in data]) * 1000
        ax.bar(x, vals, bottom=bottom, width=0.55, color=style.SERIES[i], label=g,
               edgecolor="white", linewidth=2)
        bottom += vals
    for xi, tot in zip(x, bottom):
        ax.text(xi, tot + 25, f"{tot / 1000:.2f} W", ha="center", color=style.INK, fontsize=9)
    ax.set_xticks(x, [f"{v:g} V in" for v in vins])
    ax.set_ylabel("Loss (mW)")
    ax.set_ylim(0, bottom.max() * 1.15)
    ax.set_title("Where the power goes at 5 A")
    style.subtitle(ax, "As VIN rises, switching and Coss loss grow while conduction loss shrinks")
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=8.5)
    ax.grid(axis="x", visible=False)
    fig.savefig(path)
    plt.close(fig)


def fig_fet_compare(path, rows):
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    y = np.arange(len(rows))[::-1]
    for yi, r in zip(y, rows):
        ax.plot([r["eff_34"], r["eff_28"]], [yi, yi], color=style.GRID, lw=3, zorder=1)
        ax.plot(r["eff_28"], yi, "o", color=style.SERIES[0], ms=9, mec="white", mew=2, zorder=3)
        ax.plot(r["eff_34"], yi, "o", color=style.SERIES[1], ms=9, mec="white", mew=2, zorder=3)
        if not r["derating_pass"]:
            ax.text(r["eff_28"] + 0.4, yi, "fails derating (40 V part on a 34 V bus)",
                    va="center", fontsize=8.5, color=style.CRITICAL)
    ax.set_yticks(y, [r["label"] for r in rows])
    ax.set_xlim(78, 95)
    ax.set_xlabel("Efficiency at 5 A (%)")
    ax.plot([], [], "o", color=style.SERIES[0], label="28 V in")
    ax.plot([], [], "o", color=style.SERIES[1], label="34 V in")
    ax.legend(loc="lower left", fontsize=8.5)
    ax.set_title("FET pair comparison (hand loss model)")
    style.subtitle(ax, "Same board and passives. In switching SPICE, A and B differ by under 0.2 points")
    ax.grid(axis="y", visible=False)
    fig.savefig(path)
    plt.close(fig)


def fig_bode(path, comp):
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5.6), sharex=True)
    nom = nominal_plant()
    t = loop_gain(comp, nom)
    gc = compensator_response(comp)
    gp = LM5145.k_ff * plant_response(nom)
    for resp, label, color in ((t, "Loop gain T", style.SERIES[0]),
                               (gp, "Plant (modulator x LC)", style.SERIES[1]),
                               (gc, "Type III compensator", style.SERIES[2])):
        a1.semilogx(FREQ, 20 * np.log10(np.abs(resp)), color=color, label=label)
        a2.semilogx(FREQ, np.unwrap(np.angle(resp)) * 180 / math.pi, color=color)
    # corner spread of the loop gain
    for p, _ in robustness(comp):
        tt = loop_gain(comp, p)
        a1.semilogx(FREQ, 20 * np.log10(np.abs(tt)), color=style.SERIES[0], alpha=0.12, lw=1)
        a2.semilogx(FREQ, np.unwrap(np.angle(tt)) * 180 / math.pi, color=style.SERIES[0],
                    alpha=0.12, lw=1)
    m = margins(t)
    a1.axhline(0, color=style.INK2, lw=1)
    a1.axvline(m.fc, color=style.INK2, lw=1, ls=(0, (4, 3)))
    a2.axvline(m.fc, color=style.INK2, lw=1, ls=(0, (4, 3)))
    a2.axhline(-180, color=style.INK2, lw=1)
    a1.set_ylim(-60, 80)
    a2.set_ylim(-270, 90)
    a1.set_ylabel("Gain (dB)")
    a2.set_ylabel("Phase (deg)")
    a2.set_xlabel("Frequency (Hz)")
    a1.set_title("Control loop at 28 V, 5 A")
    style.subtitle(a1, f"Crossover {m.fc / 1e3:.1f} kHz, phase margin {m.phase_margin:.0f} deg, "
                       f"gain margin {m.gain_margin:.0f} dB. Faint lines: {len(robustness(comp))} tolerance corners")
    a1.legend(loc="upper right", fontsize=8.5)
    a2.set_xlim(100, 1e6)
    fig.savefig(path)
    plt.close(fig)


def fig_vpl(path):
    import matplotlib.pyplot as plt
    offs = np.linspace(-0.8, 0.8, 33)
    v0 = CHOSEN.hs.plateau(SPEC.iout_max)
    on, off = [], []
    for o in offs:
        op = operating_point(SPEC.vin_max, SPEC.iout_max, vpl_offset=o)
        on.append(op.losses["HS switching on"] * 1000)
        off.append(op.losses["HS switching off"] * 1000)
    on, off = np.array(on), np.array(off)
    x = v0 + offs
    fig, ax = plt.subplots(figsize=(7.5, 3.9))
    for y, label, color in ((on + off, "total", style.SERIES[0]), (on, "turn-on", style.SERIES[1]),
                            (off, "turn-off", style.SERIES[2])):
        ax.plot(x, y, color=color)
        ax.text(x[-1] + 0.03, y[-1], label, va="center", fontsize=9, color=style.INK)
    ax.axvline(v0, color=style.INK2, lw=1, ls=(0, (4, 3)))
    ax.text(v0 + 0.03, 120, f"model: {v0:.2f} V", fontsize=8.5, color=style.INK2)
    ax.set_xlim(x[0], x[-1] + 0.35)
    ax.set_ylim(0, None)
    ax.set_xlabel("High-side Miller plateau voltage used (V)")
    ax.set_ylabel("HS switching loss (mW)")
    ax.set_title("Plateau voltage error moves loss between the two edges")
    style.subtitle(ax, "34 V, 5 A. Higher plateau: less gate current to turn on, more to turn off")
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    style.apply()
    IMG.mkdir(parents=True, exist_ok=True)
    comp, info = comp_design()
    d = size()

    rows = []
    for pair in CANDIDATES:
        a = operating_point(SPEC.vin_nom, SPEC.iout_max, pair=pair)
        b = operating_point(SPEC.vin_max, SPEC.iout_max, pair=pair)
        checks = derating_table(pair=pair)
        rows.append(dict(label=pair.label, eff_28=a.efficiency * 100, eff_34=b.efficiency * 100,
                         tj_hs=b.tj_hs, tj_ls=b.tj_ls,
                         derating_pass=all(c.passed for c in checks),
                         derating_fail=[f"{c.part} {c.parameter}" for c in checks if not c.passed],
                         hs_dvdt=None))

    fig_efficiency(IMG / "efficiency.png")
    fig_breakdown(IMG / "loss_breakdown.png")
    fig_fet_compare(IMG / "fet_comparison.png", rows)
    fig_bode(IMG / "bode.png", comp)
    fig_vpl(IMG / "plateau_sensitivity.png")

    points = {}
    for vin in (SPEC.vin_min, SPEC.vin_nom, SPEC.vin_max):
        for iout in (1.0, 2.5, 5.0):
            op = operating_point(vin, iout)
            wc = operating_point(vin, iout, worst_case=True)
            points[f"{vin:g}V_{iout:g}A"] = dict(
                eff=op.efficiency, eff_worst=wc.efficiency, loss=op.p_loss,
                tj_hs=op.tj_hs, tj_ls=op.tj_ls, duty=op.duty, ripple=op.ripple,
                losses=op.losses)

    rob = robustness(comp)
    results = dict(
        spec=asdict(SPEC),
        design=asdict(d),
        compensation=dict(
            r2=comp.r2, r3=comp.r3, c1=comp.c1, c2=comp.c2, c3=comp.c3, r1=comp.r1,
            r_bot=comp.r_bot, fz1=comp.fz1, fz2=comp.fz2, fp1=comp.fp1, fp2=comp.fp2,
            f0=info["f0"], f_esr=info["f_esr"],
            nominal=asdict(margins(loop_gain(comp, nominal_plant()))),
            worst_pm=min(m.phase_margin for _, m in rob),
            worst_gm=min(m.gain_margin for _, m in rob),
            fc_min=min(m.fc for _, m in rob), fc_max=max(m.fc for _, m in rob),
            n_corners=len(rob)),
        derating=[dict(part=c.part, parameter=c.parameter, applied=c.applied, rated=c.rated,
                       ratio=c.ratio, limit=c.limit_fraction, passed=c.passed, unit=c.unit)
                  for c in derating_table()],
        fet_comparison=rows,
        points=points,
        plateau=dict(hs_at_valley=CHOSEN.hs.plateau(points["28V_5A"]["losses"] and
                                                    operating_point(28, 5).i_valley),
                     hs_at_peak=CHOSEN.hs.plateau(operating_point(28, 5).i_peak),
                     hs_at_datasheet_test=CHOSEN.hs.plateau(CHOSEN.hs.id_gfs)),
    )
    (ROOT / "docs" / "results.json").write_text(json.dumps(results, indent=2, default=float) + "\n")
    print("wrote docs/results.json and", len(list(IMG.glob("*.png"))), "figures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
