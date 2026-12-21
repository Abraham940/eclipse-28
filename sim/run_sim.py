#!/usr/bin/env python3
"""Run the ECLIPSE-28 ngspice simulations and check the results against the
spec.

    python sim/run_sim.py            # all analyses, writes docs/img + sim/results.json
    python sim/run_sim.py --quick    # efficiency points only (used by CI)

Each analysis copies sim/eclipse28.cir, overrides its .param values and
.tran line, adds a .control block that writes the waveforms, runs ngspice in
batch mode and parses the result.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

NETLIST = HERE / "eclipse28.cir"
MODELS = HERE / "models.lib"

DEFAULTS = dict(VIN=28, FSW="400k", TSS="0.4m", RLOAD=2, ISTEP=2.5, TSTEP="1.0m",
                TSTEPW="0.4m", RBST=2.2, RSNUB=1e6, CSNUB="1p", LPAR="1p")


@dataclass
class Run:
    data: dict          # vector name -> np.ndarray (common time base in "time")
    measures: dict      # .meas name -> float
    log: str


def simulate(params: dict, tran: str, vectors: list[str], measures: list[str] = (),
             timeout: int = 900, hs_model: str | None = None) -> Run:
    if not shutil.which("ngspice"):
        raise RuntimeError("ngspice not found (apt install ngspice)")
    p = dict(DEFAULTS, **params)
    deck = NETLIST.read_text()
    deck = re.sub(r"^\.param .*$", ".param " + " ".join(f"{k}={v}" for k, v in p.items()),
                  deck, count=1, flags=re.M)
    deck = re.sub(r"^\.tran .*$", tran, deck, count=1, flags=re.M)
    if hs_model:
        deck = re.sub(r"^(Mhs .*) CSD18537NQ5A$", rf"\1 {hs_model}", deck, count=1, flags=re.M)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy(MODELS, tmp / "models.lib")
        out = tmp / "out.txt"
        control = ["", ".control", "set wr_singlescale", "set wr_vecnames", "run"]
        control += list(measures)
        control += [f"wrdata {out} " + " ".join(vectors), ".endc", ".end", ""]
        deck = deck.replace("\n.end\n", "\n".join(control))
        (tmp / "deck.cir").write_text(deck)
        proc = subprocess.run(["ngspice", "-b", "deck.cir"], cwd=tmp, capture_output=True,
                              text=True, timeout=timeout)
        log = proc.stdout + proc.stderr
        if not out.exists():
            raise RuntimeError("ngspice produced no output:\n" + log[-3000:])
        raw = np.loadtxt(out, skiprows=1)
        names = out.read_text().splitlines()[0].split()
    data = {n: raw[:, i] for i, n in enumerate(names)}
    meas = {}
    for m in re.finditer(r"^(\w+)\s+=\s+([-+0-9.eE]+)", log, flags=re.M):
        meas[m.group(1).lower()] = float(m.group(2))
    return Run(data=data, measures=meas, log=log)


# ---------------------------------------------------------------------------
# analyses
# ---------------------------------------------------------------------------

def steady_state(vin: float, iout: float, extra: dict | None = None, settle: float = 0.60e-3,
                 window: float = 40e-6, step: str = "1n", hs_model: str | None = None) -> dict:
    """Fast soft start, let it settle, then measure efficiency, ripple and
    switch-node extremes over the last `window` seconds."""
    t_end = settle + window
    params = dict(VIN=vin, RLOAD=5.0 / iout, TSS="0.08m", TSTEP="10", **(extra or {}))
    a, b = f"{settle:.6e}", f"{t_end:.6e}"
    rs = float(params.get("RSNUB", DEFAULTS["RSNUB"]))
    meas = [
        "let pin_v = v(vin)*i(vsense_in)",
        f"let pout_v = v(vout)*v(vout)/{5.0 / iout}",
        f"let psnub_v = (v(sw)-v(snb))*(v(sw)-v(snb))/{rs}",
        f"meas tran pin avg pin_v from={a} to={b}",
        f"meas tran pout avg pout_v from={a} to={b}",
        f"meas tran vout_avg avg v(vout) from={a} to={b}",
        f"meas tran vout_pp pp v(vout) from={a} to={b}",
        f"meas tran sw_max max v(sw) from={a} to={b}",
        f"meas tran sw_min min v(sw) from={a} to={b}",
        f"meas tran il_pp pp i(l1) from={a} to={b}",
        f"meas tran psnub avg psnub_v from={a} to={b}",
        # LS gate bounce: LS gate voltage while the HS is commanded on
        "let gls_off = v(gls)*v(hs_on)",
        f"meas tran gls_bounce max gls_off from={a} to={b}",
        # HS current spike at turn-on (Coss charge, recovery, any shoot-through)
        "let ihs = i(lpar_d)",
        f"meas tran ihs_max max ihs from={a} to={b}",
    ]
    run = simulate(params, f".tran {step} {t_end:.6e} 0 {step}", ["v(vout)", "v(sw)"], meas,
                   hs_model=hs_model)
    m = run.measures
    m["efficiency"] = m["pout"] / m["pin"]
    m["vin"], m["iout"] = vin, iout
    return m


def startup_and_step(vin: float = 28.0) -> Run:
    meas = [
        "meas tran vss max v(vout) from=0 to=0.95m",
        "meas tran v_pre avg v(vout) from=0.9m to=1.0m",
        "meas tran v_min min v(vout) from=1.0m to=1.4m",
        "meas tran v_max max v(vout) from=1.4m to=1.8m",
        "meas tran v_post avg v(vout) from=1.3m to=1.4m",
    ]
    return simulate(dict(VIN=vin, RLOAD=2, ISTEP=2.5, TSTEP="1.0m", TSTEPW="0.4m"),
                    ".tran 2n 1.8m 0 5n",
                    ["v(vout)", "i(l1)", "v(comp)", "v(sw)"], meas)


def switch_node_detail(vin: float, extra: dict) -> Run:
    params = dict(VIN=vin, RLOAD=1.0, TSS="0.08m", TSTEP="10", **extra)
    return simulate(params, ".tran 0.1n 0.6025m 0.600m 0.1n",
                    ["v(sw)", "v(ghs,sw)", "v(gls)", "i(l1)"])


def _fig_startup_step(run: Run, path: Path):
    from eclipse28 import style
    import matplotlib.pyplot as plt
    t = run.data["time"] * 1e3
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5.0), sharex=True)
    a1.plot(t, run.data["v(vout)"], color=style.SERIES[0])
    a1.set_ylabel("VOUT (V)")
    a1.set_title("Soft start, then 2.5 A to 5 A load step at 28 V")
    style.subtitle(a1, "Switching SPICE simulation (ngspice), simulated soft start shortened to 0.4 ms")
    a2.plot(t, run.data["i(l1)"], color=style.SERIES[1], lw=0.8)
    a2.set_ylabel("Inductor current (A)")
    a2.set_xlabel("Time (ms)")
    fig.savefig(path)
    plt.close(fig)


def _fig_step_zoom(run: Run, path: Path, spec):
    from eclipse28 import style
    import matplotlib.pyplot as plt
    t = run.data["time"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    for ax, t0, label in ((axes[0], 1.0e-3, "load 2.5 A to 5 A"), (axes[1], 1.4e-3, "load 5 A to 2.5 A")):
        m = (t > t0 - 20e-6) & (t < t0 + 120e-6)
        ax.plot((t[m] - t0) * 1e6, run.data["v(vout)"][m] * 1e3 - 5000, color=style.SERIES[0], lw=1.2)
        lim = spec.load_step_dev_max * spec.vout * 1e3
        for y in (-lim, lim):
            ax.axhline(y, color=style.CRITICAL, lw=1, ls=(0, (4, 3)))
        ax.set_title(label)
        ax.set_xlabel("Time from step (us)")
    axes[0].set_ylabel("VOUT - 5 V (mV)")
    axes[0].text(2, spec.load_step_dev_max * spec.vout * 1e3 + 8, "spec limit +/-3 %",
                 color=style.CRITICAL, fontsize=8.5)
    fig.savefig(path)
    plt.close(fig)


def _fig_switch_node(run: Run, path: Path):
    """Zoom on both edges of one switching cycle."""
    from eclipse28 import style
    import matplotlib.pyplot as plt
    t = run.data["time"]
    sw = run.data["v(sw)"]
    vin = sw.max()
    rise = np.where((sw[:-1] < vin / 2) & (sw[1:] >= vin / 2))[0][0]
    fall = np.where((sw[:-1] >= vin / 2) & (sw[1:] < vin / 2))[0]
    fall = fall[fall > rise][0]
    fig, axes = plt.subplots(2, 2, figsize=(9, 5.2), sharex="col", sharey="row")
    for col, (idx, label) in enumerate(((fall, "HS turn-off, LS turn-on"), (rise, "LS turn-off, HS turn-on"))):
        m = (t > t[idx] - 30e-9) & (t < t[idx] + 50e-9)
        tt = (t[m] - t[idx]) * 1e9
        axes[0, col].plot(tt, sw[m], color=style.SERIES[0], lw=1.6)
        axes[1, col].plot(tt, run.data["v(ghs,sw)"][m], color=style.SERIES[1], lw=1.6, label="HS VGS")
        axes[1, col].plot(tt, run.data["v(gls)"][m], color=style.SERIES[2], lw=1.6, label="LS VGS")
        axes[0, col].set_title(label)
        axes[1, col].set_xlabel("Time (ns)")
    axes[0, 0].set_ylabel("SW node (V)")
    axes[1, 0].set_ylabel("Gate (V)")
    axes[1, 0].legend(loc="center right", fontsize=8.5)
    axes[0, 1].annotate("LS off, HS not yet on:\nbody diode conducts (dead time)", xy=(-12, -0.8), xytext=(5, 9),
                        fontsize=8.5, color=style.INK2,
                        arrowprops=dict(arrowstyle="->", color=style.INK2, lw=1))
    fig.suptitle("Switching edges at 28 V, 5 A (ideal layout, 14 ns dead time)", x=0.02, y=1.04,
                 ha="left", fontsize=12, fontweight="bold", color=style.INK)
    fig.savefig(path)
    plt.close(fig)


def _fig_sim_vs_model(rows: list[dict], path: Path):
    from eclipse28 import style
    import matplotlib.pyplot as plt
    from eclipse28.losses import operating_point

    def model(vin, iout):
        op = operating_point(vin, iout, t_fixed=25.0)
        excl = op.losses["Inductor core (est.)"] + op.losses["PCB copper"]
        return 100 * op.p_out / (op.p_out + op.p_loss - excl)

    fig, ax = plt.subplots(figsize=(7.5, 4.0))
    dense = np.linspace(0.75, 5.0, 40)
    for i, vin in enumerate(sorted({r["vin"] for r in rows})):
        rr = [r for r in rows if r["vin"] == vin]
        x = [r["iout"] for r in rr]
        ax.plot(dense, [model(vin, a) for a in dense], color=style.SERIES[i], lw=1.5)
        ax.plot(x, [r["eff_spice"] for r in rr], "o", color=style.SERIES[i], ms=7,
                mec="white", mew=1.5)
        ax.text(x[-1] + 0.1, rr[-1]["eff_model_25c"], f"{vin:g} V", fontsize=9, va="center",
                color=style.INK)
    ax.set_xlim(0.5, 5.7)
    ax.set_xlabel("Output current (A)")
    ax.set_ylabel("Efficiency (%)")
    ax.set_title("Hand loss model vs switching SPICE")
    style.subtitle(ax, "Lines: loss model at 25 C, same loss terms SPICE has. Dots: ngspice")
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="one efficiency point (CI)")
    ap.add_argument("--replot", action="store_true", help="redraw sim_vs_model from results.json")
    args = ap.parse_args()

    from eclipse28 import style
    from eclipse28.losses import operating_point
    from eclipse28.spec import SPEC
    style.apply()
    img = ROOT / "docs" / "img"
    img.mkdir(parents=True, exist_ok=True)

    def model_25c(vin, iout):
        op = operating_point(vin, iout, t_fixed=25.0)
        excl = op.losses["Inductor core (est.)"] + op.losses["PCB copper"]
        return 100 * op.p_out / (op.p_out + op.p_loss - excl)

    if args.replot:
        rows = json.loads((HERE / "results.json").read_text())["efficiency"]
        _fig_sim_vs_model(rows, img / "sim_vs_model.png")
        return 0

    if args.quick:
        m = steady_state(28.0, 5.0)
        model = model_25c(28.0, 5.0)
        print(f"28 V 5 A: SPICE {m['efficiency'] * 100:.2f} %, model {model:.2f} %, "
              f"VOUT {m['vout_avg']:.3f} V, ripple {m['vout_pp'] * 1e3:.1f} mV")
        ok = abs(m["efficiency"] * 100 - model) < 1.5 and abs(m["vout_avg"] - 4.99) < 0.05
        return 0 if ok else 1

    results: dict = {}

    # 1. efficiency: SPICE vs model
    rows = []
    for vin in (SPEC.vin_min, SPEC.vin_nom, SPEC.vin_max):
        for iout in (1.0, 2.5, 5.0):
            m = steady_state(vin, iout)
            rows.append(dict(vin=vin, iout=iout, eff_spice=m["efficiency"] * 100,
                             eff_model_25c=model_25c(vin, iout), vout=m["vout_avg"],
                             ripple_mv=m["vout_pp"] * 1e3, gls_bounce=m["gls_bounce"]))
            print(f"{vin:g} V {iout:g} A: SPICE {rows[-1]['eff_spice']:.2f} %  "
                  f"model {rows[-1]['eff_model_25c']:.2f} %  ripple {rows[-1]['ripple_mv']:.1f} mV")
    results["efficiency"] = rows
    _fig_sim_vs_model(rows, img / "sim_vs_model.png")

    # 2. startup and load step
    run = startup_and_step(28.0)
    mm = run.measures
    results["load_step"] = dict(
        vout_before=mm["v_pre"], vout_min=mm["v_min"], vout_max_release=mm["v_max"],
        undershoot_pct=100 * (mm["v_pre"] - mm["v_min"]) / SPEC.vout,
        overshoot_pct=100 * (mm["v_max"] - mm["v_post"]) / SPEC.vout,
        startup_peak=mm["vss"])
    print("load step:", {k: round(v, 4) for k, v in results["load_step"].items()})
    _fig_startup_step(run, img / "sim_startup_step.png")
    _fig_step_zoom(run, img / "sim_load_step.png", SPEC)

    # 3. switch node detail
    run = switch_node_detail(28.0, {})
    _fig_switch_node(run, img / "sim_switch_node.png")

    # 4. FET pair A vs B in SPICE
    pair = []
    for label, hs_model in (("A: 18537 HS / 18563 LS", None), ("B: 18563 on both sides", "CSD18563Q5A")):
        for vin in (SPEC.vin_nom, SPEC.vin_max):
            m = steady_state(vin, 5.0, hs_model=hs_model, step="0.5n")
            pair.append(dict(pair=label, vin=vin, eff=m["efficiency"] * 100,
                             gls_bounce=m["gls_bounce"], ihs_peak=m["ihs_max"]))
    results["pair_spice"] = pair
    for p in pair:
        print(p)

    # 5. ringing study (qualitative, 1 nH lossless loop)
    ring = []
    for label, extra in (("no RBST, no snubber", dict(RBST=0.001)),
                         ("RBST 2.2 ohm", dict(RBST=2.2)),
                         ("RBST 4.7 ohm", dict(RBST=4.7)),
                         ("RBST 2.2 ohm + 2 ohm / 470 pF snubber", dict(RBST=2.2, RSNUB=2.0, CSNUB="470p"))):
        m = steady_state(SPEC.vin_max, 5.0, dict(LPAR="0.5n", **extra))
        ring.append(dict(config=label, sw_peak=m["sw_max"], overshoot_pct=100 * (m["sw_max"] / SPEC.vin_max - 1),
                         eff=m["efficiency"] * 100, p_snubber=m["psnub"]))
        print(ring[-1])
    results["ringing_study"] = ring

    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("wrote sim/results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
