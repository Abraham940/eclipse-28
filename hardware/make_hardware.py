#!/usr/bin/env python3
"""Generate the BOM, the pin-by-pin netlist and the reference schematic
from the design calculations.

    python hardware/make_hardware.py

Writes hardware/bom.csv, hardware/netlist.md and hardware/schematic.png.
The netlist is what you capture in KiCad; the schematic image is the
reference drawing for the README.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from eclipse28.compensation import design as comp_design  # noqa: E402
from eclipse28.design import size  # noqa: E402
from eclipse28.losses import R_BST  # noqa: E402


def eng(v: float, unit: str) -> str:
    for scale, prefix in ((1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "u"),
                          (1e-9, "n"), (1e-12, "p")):
        if abs(v) >= scale * 0.999:
            text = f"{v / scale:.3g}"
            return f"{text}{prefix}{unit}"
    return f"{v:g}{unit}"


def parts():
    d = size()
    c, _ = comp_design()
    # ref, value, description, MPN, footprint, nets, why
    return [
        ("U1", "LM5145", "Synchronous buck controller, 6-75 V", "TI LM5145RGYR", "VQFN-20 3.5x4.5",
         "see pin table", "External-FET controller so the FET loss analysis is real"),
        ("Q1", "CSD18537NQ5A", "60 V N-FET, high side", "TI CSD18537NQ5A", "SON 5x6",
         "D=VIN G=HO S=SW", "Low Qgd control FET; 60 V clears 75 % VDS derating at 34 V"),
        ("Q2", "CSD18563Q5A", "60 V N-FET, low side", "TI CSD18563Q5A", "SON 5x6",
         "D=SW G=LO S=PGND", "Low RDS(on) sync FET"),
        ("L1", "6.8uH", "Power inductor, 7.3 A Isat(10 %)", "Coilcraft XGL1060-682ME", "10x10 mm",
         "SW - VOUT", "About 30 % ripple at 400 kHz; saturation margin checked at current limit"),
        ("C1-C4", "2.2uF 100V X7R", "Input ceramic, 1210", "TDK C3225X7R2A225K230AB", "1210",
         "VIN - PGND", "Hot-loop decoupling; 34 % voltage stress"),
        ("C5", "47uF 63V", "Input bulk, hybrid polymer", "Panasonic EEH-ZA1J470P", "8x10.5 mm can",
         "VIN - PGND", "Damps the input filter; 54 % stress (a 50 V part would fail the 60 % rule)"),
        ("C6-C9", "22uF 16V X7R", "Output ceramic, 1210", "Murata GCM32ER71C226KE19L", "1210",
         "VOUT - PGND", "Carries most of the ripple current"),
        ("C10", "100uF 16V", "Output bulk, OS-CON polymer", "Panasonic 16SVPK100M", "5x5.9 mm can",
         "VOUT - PGND", "Load-step energy; its ESR zero adds phase boost"),
        ("C11", "2.2uF 16V X7R", "VCC bypass", "generic 0603/0805 X7R", "0805",
         "VCC - PGND", "Datasheet: 1 to 5 uF"),
        ("C12", "0.1uF 25V X7R", "Bootstrap", "generic 0603 X7R", "0603",
         "BST - SW", "Datasheet: 0.1 uF or larger, tight to BST and SW"),
        ("R1", eng(R_BST, "Ohm"), "Bootstrap series resistor", "generic 0603 1 %", "0603",
         "BST pin - C12", "Slows HS turn-on only; ringing knob (0 Ohm to 4.7 Ohm on the bench)"),
        ("C13", eng(d.c_ss, "F"), "Soft-start", "generic 0603 X7R", "0603",
         "SS/TRK - AGND", f"t_ss = {d.t_ss_actual * 1e3:.2f} ms"),
        ("R2", eng(d.r_t, "Ohm"), "Frequency set, 1 %", "generic 0603 1 %", "0603",
         "RT - AGND", f"fsw = {d.fsw_actual / 1e3:.0f} kHz"),
        ("R3", eng(d.r_uv1, "Ohm"), "UVLO top, 1 %", "generic 0603 1 %", "0603",
         "VIN - EN/UVLO", f"on {d.vin_on_actual:.1f} V"),
        ("R4", eng(d.r_uv2, "Ohm"), "UVLO bottom, 1 %", "generic 0603 1 %", "0603",
         "EN/UVLO - AGND", f"off {d.vin_off_actual:.1f} V"),
        ("R5", eng(d.r_ilim, "Ohm"), "Valley current limit, 1 %", "generic 0603 1 %", "0603",
         "ILIM - SW", f"about {d.i_limit_25c:.1f} A output limit at 25 C"),
        ("R6", eng(d.r_fb_top, "Ohm"), "FB top, 0.1 %", "generic 0603 0.1 %", "0603",
         "VOUT - FB", "Also R1 of the type III network"),
        ("R7", eng(d.r_fb_bot, "Ohm"), "FB bottom, 0.1 %", "generic 0603 0.1 %", "0603",
         "FB - AGND", f"VOUT = {d.vout_actual:.3f} V"),
        ("R8", eng(c.r2, "Ohm"), "Comp R2, 1 %", "generic 0603 1 %", "0603",
         "COMP - n2", f"fz1 = {c.fz1 / 1e3:.2f} kHz"),
        ("C14", eng(c.c1, "F"), "Comp C1, C0G", "generic 0603 C0G", "0603",
         "n2 - FB", ""),
        ("C15", eng(c.c2, "F"), "Comp C2, C0G", "generic 0603 C0G", "0603",
         "COMP - FB", f"fp1 = {c.fp1 / 1e3:.0f} kHz"),
        ("R9", eng(c.r3, "Ohm"), "Comp R3, 1 %", "generic 0603 1 %", "0603",
         "VOUT - n3", f"fp2 = {c.fp2 / 1e3:.0f} kHz"),
        ("C16", eng(c.c3, "F"), "Comp C3, C0G", "generic 0603 C0G", "0603",
         "n3 - FB", f"fz2 = {c.fz2 / 1e3:.2f} kHz"),
        ("R10", "10kOhm", "PGOOD pull-up", "generic 0603", "0603",
         "PGOOD - VOUT", ""),
        ("R11", "10kOhm", "SYNCIN pull-up: forced PWM", "generic 0603", "0603",
         "SYNCIN - VCC", "Fixed frequency at all loads (predictable EMI)"),
        ("C18", "0.1uF 100V X7R", "VIN pin bypass", "generic 0603 100 V", "0603",
         "VIN pin - PGND", "Local bypass at the controller"),
        ("R12", "2Ohm DNP", "Snubber R (do not populate on first build)", "generic 0805", "0805",
         "SW - n12", "Fit only if T6 shows VDS overshoot above 25 %"),
        ("C17", "470pF 100V DNP", "Snubber C (do not populate on first build)", "generic 0603 C0G 100 V",
         "0603", "n12 - PGND", "Costs about 0.12 W at 34 V when fitted"),
        ("J1, J2", "-", "Input and output terminals", "screw terminal 5.08 mm", "-",
         "VIN/PGND, VOUT/PGND", ""),
        ("TP1-TP6", "-", "Test points: VIN, SW, VOUT, COMP, PGND, FB injection", "Keystone 5000 series", "-",
         "", "TP for loop injection: 10 Ohm in series with R6 on the VOUT side"),
    ]


PINS = [
    (1, "EN/UVLO", "R3 to VIN, R4 to AGND"),
    (2, "RT", "R2 to AGND"),
    (3, "SS/TRK", "C13 to AGND"),
    (4, "COMP", "R8 (to C14), C15"),
    (5, "FB", "R6 from VOUT, R7 to AGND, C14, C15, C16"),
    (6, "AGND", "Quiet ground, single point to PGND near U1"),
    (7, "SYNCOUT", "no connect"),
    (8, "SYNCIN", "R11 to VCC (forced PWM)"),
    (9, "NC", "no connect"),
    (10, "PGOOD", "R10 to VOUT, TP"),
    (11, "ILIM", "R5 to SW (RDS(on) sensing of Q2)"),
    (12, "PGND", "Q2 source plane, C11 return"),
    (13, "LO", "Q2 gate, short wide trace"),
    (14, "VCC", "C11 to PGND, R11"),
    (15, "EP", "Exposed pad to AGND copper with vias"),
    (16, "NC", "no connect"),
    (17, "BST", "R1 to C12; C12 to SW"),
    (18, "HO", "Q1 gate, short trace routed over its SW return"),
    (19, "SW", "Switch node (Q1 source / Q2 drain), Kelvin to Q1 source"),
    (20, "VIN", "VIN bus, C18 to PGND"),
]


def write_bom(path: Path):
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Ref", "Value", "Description", "Manufacturer part", "Footprint", "Nets", "Design note"])
        for row in parts():
            w.writerow(row)


def write_netlist(path: Path):
    lines = ["# ECLIPSE-28 netlist", "",
             "Generated by `hardware/make_hardware.py` from the design calculations. Capture",
             "this in KiCad (or any schematic tool), then lay out the board with",
             "`hardware/layout-guide.md`.", "",
             "## U1 LM5145RGYR pins", "", "| Pin | Name | Connects to |", "|---:|---|---|"]
    for n, name, conn in PINS:
        lines.append(f"| {n} | {name} | {conn} |")
    lines += ["", "## Components", "", "| Ref | Value | Part | Nets | Note |", "|---|---|---|---|---|"]
    for ref, val, desc, mpn, fp, nets, note in parts():
        lines.append(f"| {ref} | {val} | {mpn} | {nets} | {note} |")
    lines += ["", "Nets n2, n3 and n12 are the internal nodes of the series RC pairs.", ""]
    path.write_text("\n".join(lines))


def draw_schematic(path: Path):
    """Reference drawing of the power stage and feedback. Coordinates are
    explicit so the drawing stays readable; the full connection list is
    netlist.md."""
    import schemdraw
    import schemdraw.elements as elm

    d = size()
    schemdraw.config(fontsize=11, lw=1.4)
    with schemdraw.Drawing(show=False) as dr:
        ic = elm.Ic(pins=[
            elm.IcPin(name="LO", pin="13", side="right", slot="1/4"),
            elm.IcPin(name="SW", pin="19", side="right", slot="2/4"),
            elm.IcPin(name="HO", pin="18", side="right", slot="3/4"),
            elm.IcPin(name="BST", pin="17", side="right", slot="4/4"),
            elm.IcPin(name="FB", pin="5", side="left", slot="1/3"),
            elm.IcPin(name="COMP", pin="4", side="left", slot="2/3"),
        ], size=(3.4, 5.4), leadlen=0.8).at((0, 0)).anchor("center")
        elm.Label().at((0, 3.1)).label("U1 LM5145", fontsize=11)

        xq = ic.SW[0] + 5.4
        y_sw = ic.SW[1]
        q1 = elm.NFet().reverse().at((xq, y_sw + 1.5))
        elm.Label().at((xq + 0.35, y_sw + 0.9)).label("Q1 CSD18537NQ5A", halign="left", fontsize=10)
        q2 = elm.NFet().reverse().at((xq, y_sw - 0.9))
        elm.Label().at((xq + 0.35, y_sw - 1.75)).label("Q2 CSD18563Q5A", halign="left", fontsize=10)
        elm.Line().at(q1.source).to((xq, y_sw))
        elm.Line().at((xq, y_sw)).to(q2.drain)
        elm.Dot().at((xq, y_sw))
        elm.Ground().at(q2.source)

        # gate drive
        elm.Line().at(ic.HO).tox(xq - 2.6)
        elm.Line().toy(q1.gate)
        elm.Line().tox(q1.gate)
        elm.Line().at(ic.LO).tox(xq - 2.6)
        elm.Line().toy(q2.gate)
        elm.Line().tox(q2.gate)
        elm.Line().at(ic.SW).tox((xq, y_sw))

        # bootstrap: BST -> R1 -> C12 -> SW
        elm.Resistor().at(ic.BST).right().length(1.6).label(f"R1 {R_BST:g}", loc="top")
        elm.Line().right().length(0.3)
        cb = elm.Capacitor().down().toy(y_sw)
        elm.Label().at((cb.start[0] - 0.25, (cb.start[1] + y_sw) / 2 + 0.55)).label("C12\n0.1u", halign="right", fontsize=10)
        elm.Dot()

        # input rail, above everything else
        y_vin = y_sw + 3.4
        elm.Line().at(q1.drain).toy(y_vin)
        elm.Line().at((xq, y_vin)).tox(xq - 1.4)
        elm.Dot(open=True).label("VIN 22 to 34 V", loc="top")
        elm.Line().at((xq, y_vin)).tox(xq + 3.4)
        elm.Dot()
        cin = elm.Capacitor().down().length(1.3)
        elm.Label().at((xq + 3.75, y_vin - 0.65)).label("C1-C5: 4 x 2.2u + 47u", halign="left", fontsize=10)
        elm.Ground().at(cin.end)

        # output filter
        x_l = xq + 1.6
        elm.Line().at((xq, y_sw)).tox(x_l)
        ind = elm.Inductor2().at((x_l, y_sw)).right().length(3.0).label("L1 6.8 uH", loc="top")
        x_out = ind.end[0] + 1.0
        elm.Line().at(ind.end).tox(x_out)
        elm.Dot()
        co = elm.Capacitor().at((x_out, y_sw)).down().length(1.8)
        elm.Label().at((x_out + 0.35, y_sw - 0.9)).label("C6-C10\n4 x 22u + 100u", halign="left", fontsize=10)
        elm.Ground().at(co.end)
        x_fb = x_out + 3.4
        elm.Line().at((x_out, y_sw)).tox(x_fb + 1.4)
        elm.Dot(open=True).label("VOUT 5 V, 5 A", loc="right")

        # feedback divider and return to FB
        elm.Dot().at((x_fb, y_sw))
        r6 = elm.Resistor().at((x_fb, y_sw)).down().length(2.0).label(f"R6 {d.r_fb_top / 1e3:.0f}k", loc="bottom")
        elm.Dot()
        elm.Resistor().down().length(1.8).label(f"R7 {d.r_fb_bot / 1e3:.2f}k", loc="bottom")
        elm.Ground()
        y_fbl = r6.end[1] - 3.2
        elm.Line().at(ic.FB).left().length(0.6)
        elm.Line().toy(y_fbl)
        elm.Line().tox(x_fb - 0.8)
        elm.Line().toy(r6.end)
        elm.Line().tox(r6.end)
        elm.Line().at(ic.COMP).left().length(1.4)
        elm.Dot(open=True).label("COMP", loc="left")
        elm.Label().at(((ic.FB[0] + x_fb) / 2, y_fbl - 0.45)).label(
            "The type III compensation network between VOUT, FB and COMP is drawn in compensation.png", fontsize=9)

        dr.save(str(path), dpi=150)


def draw_compensation(path: Path):
    import schemdraw
    import schemdraw.elements as elm

    c, _ = comp_design()
    d = size()
    schemdraw.config(fontsize=11, lw=1.4)
    with schemdraw.Drawing(show=False) as dr:
        op = elm.Opamp(leads=True).label("error\namp", loc="center", fontsize=8)
        fb_y = op.in1[1]
        fbn = (op.in1[0] - 3.0, fb_y)
        elm.Line().at(op.in1).tox(fbn[0])
        elm.Dot().at(fbn)
        # + input: reference
        elm.Line().at(op.in2).down().length(1.4)
        elm.Label().label("0.8 V reference (soft-started)", loc="bottom", fontsize=9)
        # R7 from a point between FB node and the op-amp
        x7 = fbn[0] + 1.0
        elm.Dot().at((x7, fb_y))
        elm.Resistor().at((x7, fb_y)).down().length(2.6).label(f"R7 {d.r_fb_bot / 1e3:.2f}k", loc="bottom")
        elm.Ground()
        # R6 from VOUT
        r6 = elm.Resistor().at(fbn).left().length(3.0).label(f"R6 {d.r_fb_top / 1e3:.0f}k", loc="top")
        vout = r6.end
        elm.Dot()
        elm.Line().at(vout).left().length(0.8)
        elm.Dot(open=True).label("VOUT", loc="left")
        # R9 + C16 from VOUT into the FB node from below
        y_low = fb_y - 1.6
        elm.Line().at(vout).toy(y_low)
        elm.Resistor().right().length(1.4).label(f"R9 {c.r3:.0f}", loc="bottom")
        elm.Capacitor().right().tox(fbn[0]).label(f"C16 {c.c3 * 1e9:.1f}n", loc="bottom")
        elm.Line().toy(fb_y)
        # Zf from FB node to COMP
        x_c = op.out[0] + 0.8
        y1 = fb_y + 2.0
        y2 = fb_y + 3.4
        elm.Line().at(fbn).toy(y2)
        elm.Dot().at((fbn[0], y1))
        elm.Resistor().at((fbn[0], y1)).right().length(2.4).label(f"R8 {c.r2 / 1e3:.2f}k", loc="top")
        elm.Capacitor().right().tox(x_c).label(f"C14 {c.c1 * 1e9:.0f}n", loc="top")
        elm.Capacitor().at((fbn[0], y2)).right().tox(x_c).label(f"C15 {c.c2 * 1e12:.0f}p", loc="top")
        elm.Line().at((x_c, y2)).toy(op.out)
        elm.Dot().at((x_c, y1))
        elm.Line().at(op.out).tox(x_c + 0.9)
        elm.Dot().at((x_c, op.out[1]))
        elm.Dot(open=True).at((x_c + 0.9, op.out[1])).label("COMP", loc="right")
        elm.Label().at((vout[0] - 0.8, y_low - 2.1)).label(
            f"Zeros {c.fz1 / 1e3:.2f} and {c.fz2 / 1e3:.2f} kHz, poles near fsw/2 "
            f"({c.fp1 / 1e3:.0f} and {c.fp2 / 1e3:.0f} kHz)", fontsize=9, halign="left")
        dr.save(str(path), dpi=150)


def main() -> int:
    write_bom(HERE / "bom.csv")
    write_netlist(HERE / "netlist.md")
    draw_schematic(HERE / "schematic.png")
    draw_compensation(HERE / "compensation.png")
    print("wrote hardware/bom.csv, netlist.md, schematic.png, compensation.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
