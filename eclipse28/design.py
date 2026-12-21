"""Component sizing: every passive and programming resistor, with the
equation that produced it, so docs/DESIGN.md and the BOM come from the same
numbers."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .losses import operating_point, ripple_current
from .parts import (CHOSEN, CIN_BULK, CIN_CER, COUT_BULK, COUT_CER, LM5145,
                    XGL1060_682)
from .spec import SPEC

E96 = [1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30, 1.33, 1.37,
       1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74, 1.78, 1.82, 1.87, 1.91,
       1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32, 2.37, 2.43, 2.49, 2.55, 2.61, 2.67,
       2.74, 2.80, 2.87, 2.94, 3.01, 3.09, 3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74,
       3.83, 3.92, 4.02, 4.12, 4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23,
       5.36, 5.49, 5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32,
       7.50, 7.68, 7.87, 8.06, 8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76]
E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]


def snap(value: float, series=E96) -> float:
    """Nearest standard value (by ratio)."""
    exp = math.floor(math.log10(value))
    best = None
    for e in (exp - 1, exp, exp + 1):
        for m in series:
            cand = m * 10 ** e
            if best is None or abs(math.log(cand / value)) < abs(math.log(best / value)):
                best = cand
    return best


def bank_impedance(f, n_cer: int = 4):
    """Complex impedance of the output capacitor bank (ceramic || polymer)."""
    import numpy as np
    s = 2j * math.pi * np.asarray(f, dtype=float)
    z_cer = COUT_CER.esr / n_cer + 1 / (s * n_cer * COUT_CER.c * COUT_CER.dc_bias_factor)
    z_poly = COUT_BULK.esr + 1 / (s * COUT_BULK.c)
    return 1 / (1 / z_cer + 1 / z_poly)


def output_ripple(dil: float, fsw: float, n_cer: int = 4, harmonics: int = 41) -> float:
    """Peak-to-peak output ripple for a symmetric triangular ripple current
    of dil pk-pk. (The real waveform is asymmetric with D, but the ripple
    amplitude differs by only a few percent.)"""
    import numpy as np
    t = np.linspace(0, 1 / fsw, 2001)
    v = np.zeros_like(t)
    for k in range(1, harmonics + 1, 2):
        amp = 4 * dil / (math.pi ** 2 * k ** 2)       # triangle Fourier series, pk
        z = bank_impedance(k * fsw, n_cer)
        v += amp * abs(z) * np.cos(2 * math.pi * k * fsw * t + np.angle(z))
    return float(v.max() - v.min())


@dataclass
class Design:
    # programming resistors and caps
    r_fb_top: float
    r_fb_bot: float
    vout_actual: float
    r_t: float
    fsw_actual: float
    c_ss: float
    t_ss_actual: float
    r_uv1: float
    r_uv2: float
    vin_on_actual: float
    vin_off_actual: float
    r_ilim: float
    i_limit_25c: float
    # power stage
    l: float
    ripple_max: float
    i_peak_limit: float
    i_peak_normal: float
    n_cin_cer: int
    n_cout_cer: int
    c_out_eff: float
    esr_out: float
    c_in_eff: float
    v_ripple_out: float
    i_cin_rms_max: float
    v_ripple_in: float
    t_on_min_actual: float
    t_off_min_actual: float


def size(spec=SPEC) -> Design:
    ctl, ind = LM5145, XGL1060_682

    # Output divider: Vout = Vref (1 + Rtop / Rbot). Rtop is fixed by the
    # compensation design (it is R1 of the type III network).
    r_top = 10e3
    r_bot = snap(r_top * ctl.vref / (spec.vout - ctl.vref))
    vout_actual = ctl.vref * (1 + r_top / r_bot)

    # Frequency: RT = 1e10 / fsw (datasheet table fit)
    r_t = snap(ctl.rt_constant / spec.fsw)
    fsw_actual = ctl.rt_constant / r_t

    # Soft start: t_ss = C_ss * Vref / I_ss
    c_ss = snap(spec.t_ss * ctl.i_ss / ctl.vref, E12)
    t_ss_actual = c_ss * ctl.vref / ctl.i_ss

    # Input UVLO with hysteresis current: R_UV1 = dV / I_hyst,
    # R_UV2 = R_UV1 * V_EN / (Vin_on - V_EN)
    r_uv1 = snap((spec.uvlo_on - spec.uvlo_off) / ctl.i_en_hyst)
    r_uv2 = snap(r_uv1 * ctl.en_on / (spec.uvlo_on - ctl.en_on))
    vin_on = ctl.en_on * (r_uv1 + r_uv2) / r_uv2
    vin_off = vin_on - ctl.i_en_hyst * r_uv1

    # Valley current limit, RDS(on) sensing of the LS FET. The limit trips
    # when the valley current exceeds I_ILIM * R_ILIM / RDS(on). For an
    # output current limit I_cl the valley at that load is I_cl - dI/2; use
    # the smallest ripple (min Vin) so the limit is never below target.
    # The ILIM current tempco (+4500 ppm/C) tracks RDS(on), so the 25 C
    # values are used on both sides. Check this against the LM5145
    # datasheet current-limit section before ordering.
    dil_min = ripple_current(spec.vin_min, spec.vout, ind.l, spec.fsw)
    r_ls25 = CHOSEN.ls.rds(ctl.vcc)
    r_ilim = snap((spec.i_limit - dil_min / 2) * r_ls25 / ctl.i_ilim_rdson)
    i_limit_25 = ctl.i_ilim_rdson * r_ilim / r_ls25 + dil_min / 2

    # Peak inductor current, two cases (largest ripple: Vin max, L at -20 %):
    #   normal: full load, must stay under Isat(10 %)
    #   fault:  sitting at the valley current limit, must stay under Isat(20 %).
    #           The trip point moves with LS RDS(on) part-to-part spread, so the
    #           valley threshold gets a 1.2x tolerance factor (RDS(on) min is
    #           not published; 1.2x covers roughly -15 % RDS(on) plus ILIM
    #           current tolerance).
    dil_max_wc = ripple_current(spec.vin_max, spec.vout, ind.l * (1 - ind.tol), spec.fsw)
    i_valley_trip = ctl.i_ilim_rdson * r_ilim / r_ls25
    i_peak_normal = spec.iout_max + dil_max_wc / 2
    i_peak_limit = 1.2 * i_valley_trip + dil_max_wc
    dil_max = ripple_current(spec.vin_max, spec.vout, ind.l, spec.fsw)

    # Output capacitance with DC bias derating
    n_cout = 4
    c_out_eff = n_cout * COUT_CER.c * COUT_CER.dc_bias_factor + COUT_BULK.c
    esr_out = 1.0 / (n_cout / COUT_CER.esr + 1.0 / COUT_BULK.esr)
    # Ripple (worst at max Vin). The two branches do not share ripple current
    # equally: at fsw the ceramic branch is far lower impedance, so the
    # textbook dI/(8 f C) + dI*ESR with lumped C and parallel ESR
    # underestimates it. Push the triangular inductor ripple through the
    # actual bank impedance, harmonic by harmonic.
    v_rip = output_ripple(dil_max, spec.fsw, n_cout)

    # Input: RMS current worst near D = 0.5; within 22..34 V it is worst at Vin min
    n_cin = 4
    d_hi = spec.vout / spec.vin_min
    i_cin_rms = spec.iout_max * math.sqrt(d_hi * (1 - d_hi))
    c_in_eff = n_cin * CIN_CER.c * CIN_CER.dc_bias_factor
    v_rip_in = spec.iout_max * d_hi * (1 - d_hi) / (spec.fsw * c_in_eff)

    return Design(
        r_fb_top=r_top, r_fb_bot=r_bot, vout_actual=vout_actual,
        r_t=r_t, fsw_actual=fsw_actual, c_ss=c_ss, t_ss_actual=t_ss_actual,
        r_uv1=r_uv1, r_uv2=r_uv2, vin_on_actual=vin_on, vin_off_actual=vin_off,
        r_ilim=r_ilim, i_limit_25c=i_limit_25,
        l=ind.l, ripple_max=dil_max, i_peak_limit=i_peak_limit, i_peak_normal=i_peak_normal,
        n_cin_cer=n_cin, n_cout_cer=n_cout, c_out_eff=c_out_eff, esr_out=esr_out,
        c_in_eff=c_in_eff, v_ripple_out=v_rip, i_cin_rms_max=i_cin_rms,
        v_ripple_in=v_rip_in,
        t_on_min_actual=(spec.vout / spec.vin_max) / spec.fsw,
        t_off_min_actual=(1 - spec.vout / spec.vin_min) / spec.fsw,
    )


# ----------------------------------------------------------------------------
# Derating
# ----------------------------------------------------------------------------

@dataclass
class DerateCheck:
    part: str
    parameter: str
    applied: float
    rated: float
    limit_fraction: float
    unit: str

    @property
    def ratio(self) -> float:
        return self.applied / self.rated

    @property
    def passed(self) -> bool:
        return self.ratio <= self.limit_fraction + 1e-9


def derating_table(pair=CHOSEN, spec=SPEC, vds_overshoot: float = 0.25) -> list[DerateCheck]:
    """Voltage and temperature derating at the worst-case corner.

    vds_overshoot: switch-node ringing allowance as a fraction of Vin.
    Peak VDS = Vin_max * (1 + overshoot). Bench measurement must confirm the
    real overshoot is below this (see bench/test-plan.md, test T6).
    """
    vpk = spec.vin_max * (1 + vds_overshoot)
    hot = operating_point(spec.vin_max, spec.iout_max, pair=pair, worst_case=True)
    d = size(spec)
    checks = [
        DerateCheck(f"{pair.hs.name} (HS)", "VDS peak", vpk, pair.hs.vds_rating, spec.v_derate_fet, "V"),
        DerateCheck(f"{pair.ls.name} (LS)", "VDS peak", vpk, pair.ls.vds_rating, spec.v_derate_fet, "V"),
        DerateCheck(f"{pair.hs.name} (HS)", "VGS", LM5145.vcc, 20.0, 0.60, "V"),
        DerateCheck(f"{pair.ls.name} (LS)", "VGS", LM5145.vcc, 20.0, 0.60, "V"),
        DerateCheck(f"{pair.hs.name} (HS)", "TJ (worst case)", hot.tj_hs, spec.tj_max_derated, 1.0, "C"),
        DerateCheck(f"{pair.ls.name} (LS)", "TJ (worst case)", hot.tj_ls, spec.tj_max_derated, 1.0, "C"),
        DerateCheck(LM5145.name, "VIN", vpk, LM5145.vin_max, 0.80, "V"),
        DerateCheck(CIN_CER.name, "Voltage", spec.vin_max, CIN_CER.v_rating, spec.v_derate_cap, "V"),
        DerateCheck(CIN_BULK.name, "Voltage", spec.vin_max, CIN_BULK.v_rating, spec.v_derate_cap, "V"),
        DerateCheck(COUT_CER.name, "Voltage", spec.vout, COUT_CER.v_rating, spec.v_derate_cap, "V"),
        DerateCheck(COUT_BULK.name, "Voltage", spec.vout, COUT_BULK.v_rating, spec.v_derate_cap, "V"),
        DerateCheck(XGL1060_682.name, "Peak at full load vs Isat(10%)", d.i_peak_normal,
                    XGL1060_682.isat_10, 1.0, "A"),
        DerateCheck(XGL1060_682.name, "Peak at current limit vs Isat(20%)", d.i_peak_limit,
                    XGL1060_682.isat_20, 1.0, "A"),
        DerateCheck(CIN_BULK.name, "Ripple current share", d.i_cin_rms_max * 0.25,
                    CIN_BULK.ripple_rating, 0.50, "A rms"),
    ]
    return checks
