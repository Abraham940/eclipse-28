"""Voltage-mode type III compensation for the LM5145.

The LM5145 uses line feedforward: its PWM ramp amplitude is VIN / 15, so
the modulator times VIN is a constant 15 V/V and the loop gain does not move
with the bus voltage. That leaves the LC filter (with ESR and damping) as the
plant, and a type III network (two zeros, two poles plus the integrator) to
get phase boost through the LC resonance.

The power stage is evaluated exactly in the frequency domain: the output
capacitor bank is the parallel combination of the ceramic branch and the
polymer branch, each with its own ESR, so no single-ESR-zero approximation
is needed. The error amplifier is modeled with finite DC gain and
gain-bandwidth, using the full node equation including the bottom divider
resistor.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from .design import E12, E96, snap, size
from .losses import R_PCB
from .parts import CHOSEN, COUT_BULK, COUT_CER, LM5145, XGL1060_682
from .spec import SPEC

FREQ = np.logspace(1, math.log10(2e6), 1200)


@dataclass(frozen=True)
class Plant:
    l: float
    c_cer: float      # total effective ceramic capacitance
    esr_cer: float    # total ceramic branch ESR
    c_poly: float
    esr_poly: float
    r_series: float   # DCR + average switch resistance + copper
    r_load: float
    label: str = "nominal"


@dataclass(frozen=True)
class TypeIII:
    r1: float   # top divider resistor (also the input resistor of the network)
    r2: float
    r3: float
    c1: float
    c2: float
    c3: float
    r_bot: float

    @property
    def fz1(self): return 1 / (2 * math.pi * self.r2 * self.c1)

    @property
    def fz2(self): return 1 / (2 * math.pi * (self.r1 + self.r3) * self.c3)

    @property
    def fp1(self): return (self.c1 + self.c2) / (2 * math.pi * self.r2 * self.c1 * self.c2)

    @property
    def fp2(self): return 1 / (2 * math.pi * self.r3 * self.c3)


def nominal_plant(iout: float = SPEC.iout_max, vin: float = SPEC.vin_nom) -> Plant:
    d = size()
    n = d.n_cout_cer
    duty = SPEC.vout / vin
    r_sw = duty * CHOSEN.hs.rds(LM5145.vcc - 0.5) + (1 - duty) * CHOSEN.ls.rds(LM5145.vcc)
    return Plant(
        l=XGL1060_682.l,
        c_cer=n * COUT_CER.c * COUT_CER.dc_bias_factor,
        esr_cer=COUT_CER.esr / n,
        c_poly=COUT_BULK.c,
        esr_poly=COUT_BULK.esr,
        r_series=XGL1060_682.dcr + r_sw + R_PCB,
        r_load=SPEC.vout / iout,
    )


def plant_response(p: Plant, f=FREQ) -> np.ndarray:
    """Vout / Vsw: the LC filter with load and both capacitor branches."""
    s = 2j * math.pi * f
    z_cer = p.esr_cer + 1 / (s * p.c_cer)
    z_poly = p.esr_poly + 1 / (s * p.c_poly)
    z_cap = 1 / (1 / z_cer + 1 / z_poly)
    z_out = 1 / (1 / z_cap + 1 / p.r_load)
    return z_out / (z_out + p.r_series + s * p.l)


def compensator_response(c: TypeIII, f=FREQ, ideal: bool = False) -> np.ndarray:
    """VCOMP / VOUT magnitude-and-phase of the type III network, sign
    convention such that negative feedback is already accounted for."""
    s = 2j * math.pi * f
    z_in = 1 / (1 / c.r1 + 1 / (c.r3 + 1 / (s * c.c3)))
    z_f = 1 / (1 / (c.r2 + 1 / (s * c.c1)) + s * c.c2)
    if ideal:
        return z_f / z_in
    a0 = 10 ** (LM5145.ea_gain_db / 20)
    wp = 2 * math.pi * LM5145.ea_gbw / a0
    a = a0 / (1 + s / wp)
    y = 1 / z_in + 1 / z_f + 1 / c.r_bot
    return (1 / z_in) / (y / a + 1 / z_f)


def loop_gain(c: TypeIII, p: Plant, f=FREQ) -> np.ndarray:
    return compensator_response(c, f) * LM5145.k_ff * plant_response(p, f)


@dataclass
class Margins:
    fc: float
    phase_margin: float
    gain_margin: float


def margins(t: np.ndarray, f=FREQ) -> Margins:
    mag = np.abs(t)
    phase = np.unwrap(np.angle(t)) * 180 / math.pi
    # gain crossover: last downward crossing of 0 dB
    idx = np.where((mag[:-1] >= 1) & (mag[1:] < 1))[0]
    if len(idx) == 0:
        return Margins(float("nan"), float("nan"), float("nan"))
    i = idx[-1]
    fc = float(np.interp(0, [-math.log(mag[i]), -math.log(mag[i + 1])], [f[i], f[i + 1]]))
    pc = float(np.interp(fc, f, phase))
    pm = 180 + pc
    # phase crossover above fc: where phase hits -180 (mod 360)
    gm = float("inf")
    wrapped = (phase + 180) % 360 - 180
    for j in range(i, len(f) - 1):
        if wrapped[j] > -180 + 1e-9 and abs(wrapped[j]) > 90 and np.sign(wrapped[j]) != np.sign(wrapped[j + 1]) \
                and abs(wrapped[j] - wrapped[j + 1]) > 180:
            gm = -20 * math.log10(mag[j])
            break
    return Margins(fc, pm, gm)


def lc_resonance(p: Plant) -> float:
    return 1 / (2 * math.pi * math.sqrt(p.l * (p.c_cer + p.c_poly)))


def design(fc_target: float = 30e3) -> tuple[TypeIII, dict]:
    """Pole/zero placement, then solve R2 for the crossover and snap to
    standard values:
        zero 1 at f0 / 2 and zero 2 at the LC resonance f0 (phase boost
        through the -180 deg LC phase drop)
        both poles at fsw / 2 (roll off switching noise)

    The textbook placement puts pole 1 on the output capacitor ESR zero to
    cancel it. That was tried first (fc = 40 kHz): 53 deg nominal but only
    31 deg at the low-L, low-C, low-ESR corner, because the polymer ESR (and
    so the zero) moves a lot with temperature and aging. Leaving the ESR
    zero uncancelled lets it contribute phase boost instead, and a sweep of
    placements (docs/DESIGN.md, section 6) gave the best worst-case margin
    with this arrangement at fc = 30 kHz (fsw / 13).
    """
    d = size()
    p = nominal_plant()
    f0 = lc_resonance(p)
    f_esr = 1 / (2 * math.pi * p.esr_poly * p.c_poly)
    fz1, fz2 = 0.5 * f0, 1.0 * f0
    fp1, fp2 = SPEC.fsw / 2, SPEC.fsw / 2
    r1, r_bot = d.r_fb_top, d.r_fb_bot
    r3 = r1 / (fp2 / fz2 - 1)
    c3 = 1 / (2 * math.pi * r3 * fp2)

    def build(r2: float) -> TypeIII:
        c1 = 1 / (2 * math.pi * r2 * fz1)
        c2 = c1 / (2 * math.pi * r2 * c1 * fp1 - 1)
        return TypeIII(r1, r2, r3, c1, c2, c3, r_bot)

    lo, hi = 100.0, 1e6
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        f_c = np.array([fc_target])
        gain = abs(loop_gain(build(mid), p, f_c)[0])
        lo, hi = (mid, hi) if gain < 1 else (lo, mid)
    exact = build(math.sqrt(lo * hi))
    snapped = TypeIII(
        r1=exact.r1, r_bot=exact.r_bot,
        r2=snap(exact.r2, E96), r3=snap(exact.r3, E96),
        c1=snap(exact.c1, E12), c2=snap(exact.c2, E12), c3=snap(exact.c3, E12),
    )
    info = dict(f0=f0, f_esr=f_esr, fz1_target=fz1, fz2_target=fz2, fp1_target=fp1,
                fp2_target=fp2, fc_target=fc_target, exact=exact)
    return snapped, info


def corners() -> list[Plant]:
    """Plant corners for the robustness check: load, inductance tolerance,
    ceramic capacitance (tolerance and bias), polymer capacitance and ESR."""
    base = nominal_plant()
    out = [base]
    for iout in (0.5, SPEC.iout_max):
        for lf in (0.8, 1.2):
            for cf in (0.7, 1.1):
                for esr_f in (0.5, 1.5):
                    q = nominal_plant(iout=iout)
                    out.append(replace(q, l=q.l * lf, c_cer=q.c_cer * cf, c_poly=q.c_poly * cf,
                                       esr_poly=q.esr_poly * esr_f,
                                       label=f"I={iout}A L x{lf} C x{cf} ESR x{esr_f}"))
    return out


def robustness(c: TypeIII) -> list[tuple[Plant, Margins]]:
    return [(p, margins(loop_gain(c, p))) for p in corners()]
