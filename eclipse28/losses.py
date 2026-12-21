r"""Synchronous buck loss model.

Every loss term is computed separately so the breakdown can be plotted and
each one traced to an equation in docs/DESIGN.md. Junction temperature and
RDS(on) are solved together, because RDS(on) rises with temperature and the
temperature rises with RDS(on) losses.

Turn-on and turn-off are treated separately: the high-side FET turns on at
the inductor valley current and turns off at the peak current, and the gate
drive current is different in each direction (1.5 ohm pull-up versus 0.9 ohm
pull-down, driven against the Miller plateau voltage at that current).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

from .parts import CHOSEN, LM5145, XGL1060_682, Controller, FetPair, Inductor
from .parts import CIN_BULK, CIN_CER, COUT_BULK, COUT_CER
from .spec import SPEC, Spec

RDS_TEMPCO = 0.0045      # 1/C, NexFET normalized RDS(on) vs TJ is about 1.34x at 100 C
CU_TEMPCO = 0.00393      # 1/C, copper
BST_DROP = 0.5           # V, bootstrap diode drop: HS gate sees VCC minus this
R_PCB = 2e-3             # ohm, input-to-output copper path estimate (2 oz, short loops)
R_BST = 2.2              # ohm, series bootstrap resistor (slows HS turn-on only)
N_CIN_CER = 4
N_COUT_CER = 4


@dataclass
class OperatingPoint:
    vin: float
    iout: float
    duty: float
    ripple: float           # A pk-pk
    i_peak: float
    i_valley: float
    tj_hs: float
    tj_ls: float
    t_inductor: float
    losses: dict = field(default_factory=dict)

    @property
    def p_out(self) -> float:
        return SPEC.vout * self.iout

    @property
    def p_loss(self) -> float:
        return sum(self.losses.values())

    @property
    def efficiency(self) -> float:
        return self.p_out / (self.p_out + self.p_loss) if self.iout > 0 else 0.0

    @property
    def p_hs(self) -> float:
        return sum(v for k, v in self.losses.items() if k.startswith("HS"))

    @property
    def p_ls(self) -> float:
        return sum(v for k, v in self.losses.items() if k.startswith("LS"))

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(p_out=self.p_out, p_loss=self.p_loss, efficiency=self.efficiency,
                 p_hs=self.p_hs, p_ls=self.p_ls)
        return d


def ripple_current(vin: float, vout: float, l: float, fsw: float) -> float:
    d = vout / vin
    return (vin - vout) * d / (l * fsw)


def operating_point(vin: float, iout: float, pair: FetPair = CHOSEN,
                    ind: Inductor = XGL1060_682, ctl: Controller = LM5145,
                    spec: Spec = SPEC, worst_case: bool = False,
                    fsw: float | None = None, vpl_offset: float = 0.0,
                    t_fixed: float | None = None) -> OperatingPoint:
    """Solve every loss term at one (vin, iout) point.

    worst_case: use max RDS(on), max DCR, and inductance at -20 % tolerance.
    vpl_offset: shifts both plateau voltages, for the sensitivity study.
    t_fixed: hold every temperature at this value (no self-heating), used to
             compare against the 25 C SPICE models.
    """
    fsw = fsw or spec.fsw
    vout = spec.vout
    l = ind.l * (1 - ind.tol if worst_case else 1.0)
    # Account for the voltage lost across the switches and copper when
    # working out the real duty cycle (first-order: use the drop at 25 C).
    hs, ls = pair.hs, pair.ls
    v_hs_drive = ctl.vcc - BST_DROP
    v_ls_drive = ctl.vcc
    r_hs25 = hs.rds(v_hs_drive, worst_case)
    r_ls25 = ls.rds(v_ls_drive, worst_case)
    dcr25 = ind.dcr_max if worst_case else ind.dcr

    tj_hs = tj_ls = t_ind = spec.t_board if t_fixed is None else t_fixed
    losses: dict[str, float] = {}
    for _ in range(40):
        r_hs = r_hs25 * (1 + RDS_TEMPCO * (tj_hs - 25))
        r_ls = r_ls25 * (1 + RDS_TEMPCO * (tj_ls - 25))
        dcr = dcr25 * (1 + CU_TEMPCO * (t_ind - 25))
        r_avg_drop = iout * (dcr + R_PCB)
        d = (vout + r_avg_drop + iout * r_ls) / (vin - iout * r_hs + iout * r_ls)
        d = min(max(d, 0.0), 1.0)
        dil = (vin - vout) * d / (l * fsw)
        i_pk = iout + dil / 2
        i_vl = iout - dil / 2
        irms2 = iout ** 2 + dil ** 2 / 12.0

        # --- conduction --------------------------------------------------
        losses["HS conduction"] = irms2 * d * r_hs
        losses["LS conduction"] = irms2 * (1 - d) * r_ls

        # --- high-side switching (plateau-voltage method) ----------------
        # Turn-on: the HS current rises from 0 to i_valley while the gate
        # crosses Qgs2 = Qgs - Qg(th), then VDS falls while the gate sits on
        # the plateau and supplies Qgd. If the valley current is negative
        # (light load, forced PWM) the LS body diode is not conducting and
        # the turn-on is soft: no overlap loss.
        i_on = max(i_vl, 0.0)
        vpl_on = hs.plateau(i_on) + vpl_offset
        vpl_off = hs.plateau(i_pk) + vpl_offset
        rg_on = ctl.r_pullup + R_BST + hs.rg
        rg_off = ctl.r_pulldown + hs.rg
        ig_on = max(v_hs_drive - vpl_on, 0.05) / rg_on
        ig_off = max(vpl_off, 0.05) / rg_off
        qgs2 = hs.qgs - hs.qg_th
        t_on = (qgs2 + hs.qgd) / ig_on
        t_off = (qgs2 + hs.qgd) / ig_off
        losses["HS switching on"] = 0.5 * vin * i_on * t_on * fsw
        losses["HS switching off"] = 0.5 * vin * i_pk * t_off * fsw

        # --- capacitive and charge losses ---------------------------------
        losses["HS+LS Coss"] = 0.5 * (hs.qoss_at(vin) + ls.qoss_at(vin)) * vin * fsw
        # Reverse recovery: the LS body diode conducts in the dead time and is
        # then hard-commutated by the HS turn-on. Qrr is scaled linearly from
        # the datasheet test current to the actual diode current (assumption).
        qrr = ls.qrr * (i_on / ls.i_rr_test)
        losses["LS reverse recovery"] = qrr * vin * fsw
        losses["LS dead time"] = ls.vsd * (i_on + max(i_pk, 0)) * ctl.dead_time * fsw

        # --- gate drive and controller ------------------------------------
        # Gate charge comes out of VIN through the VCC LDO, so it costs VIN,
        # not VCC. This is the term people most often get wrong.
        q_total = hs.qg(v_hs_drive) + ls.qg(v_ls_drive)
        losses["Gate drive (from VIN)"] = q_total * fsw * vin
        losses["Controller quiescent"] = ctl.i_q * vin

        # --- passives -------------------------------------------------------
        losses["Inductor DCR"] = irms2 * dcr
        losses["Inductor core (est.)"] = (ind.core_loss_ref
                                          * (dil / ind.core_ref_ripple) ** 2.0
                                          * (fsw / ind.core_ref_fsw) ** 1.3)
        i_cin_rms = iout * math.sqrt(d * (1 - d)) if iout > 0 else 0.0
        esr_cin = 1.0 / (N_CIN_CER / CIN_CER.esr + 1.0 / CIN_BULK.esr)
        losses["Input caps ESR"] = i_cin_rms ** 2 * esr_cin
        i_cout_rms = dil / math.sqrt(12.0)
        esr_cout = 1.0 / (N_COUT_CER / COUT_CER.esr + 1.0 / COUT_BULK.esr)
        losses["Output caps ESR"] = i_cout_rms ** 2 * esr_cout
        losses["PCB copper"] = irms2 * R_PCB

        # --- thermal update -------------------------------------------------
        p_hs = sum(v for k, v in losses.items() if k.startswith("HS")) \
            - 0.5 * losses["HS+LS Coss"]
        p_ls = sum(v for k, v in losses.items() if k.startswith("LS")) \
            + 0.5 * losses["HS+LS Coss"]
        new_hs = spec.t_board + p_hs * hs.rth_ja
        new_ls = spec.t_board + p_ls * ls.rth_ja
        new_ind = spec.t_board + 40.0 * (math.sqrt(irms2) / ind.irms_40) ** 2
        if t_fixed is not None:
            break
        if abs(new_hs - tj_hs) < 0.01 and abs(new_ls - tj_ls) < 0.01:
            tj_hs, tj_ls, t_ind = new_hs, new_ls, new_ind
            break
        tj_hs, tj_ls, t_ind = new_hs, new_ls, new_ind

    return OperatingPoint(vin=vin, iout=iout, duty=d, ripple=dil, i_peak=i_pk,
                          i_valley=i_vl, tj_hs=tj_hs, tj_ls=tj_ls,
                          t_inductor=t_ind, losses=dict(losses))


def efficiency_curve(vin: float, loads, **kw) -> list[OperatingPoint]:
    return [operating_point(vin, i, **kw) for i in loads]
