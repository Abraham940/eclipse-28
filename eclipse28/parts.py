"""Datasheet parameters for every part the analysis depends on.

Every number here is copied from a manufacturer datasheet (typical values
unless the field name says max). Where the datasheet does not give a value
directly, the field is derived and the derivation is written next to it.
If you swap a part, this is the only file that should need editing.

Sources:
  LM5145       https://www.ti.com/lit/ds/symlink/lm5145.pdf
  CSD18537NQ5A https://www.ti.com/lit/ds/symlink/csd18537nq5a.pdf
  CSD18563Q5A  https://www.ti.com/lit/ds/symlink/csd18563q5a.pdf
  CSD18509Q5B  https://www.ti.com/lit/ds/symlink/csd18509q5b.pdf
  XGL1060      https://www.coilcraft.com/en-us/products/power/shielded-inductors/molded-inductor/xgl/xgl1060/
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Controller:
    name: str
    vin_max: float          # V, recommended operating max
    vcc: float              # V, gate-drive bias from internal LDO
    vref: float             # V, feedback reference
    r_pullup: float         # ohm, gate driver pull-up (HO and LO)
    r_pulldown: float       # ohm, gate driver pull-down
    dead_time: float        # s, adaptive dead time each edge
    k_ff: float             # V/V, PWM ramp = VIN / k_ff (line feedforward)
    ramp_valley: float      # V
    ea_gain_db: float       # error amp DC gain
    ea_gbw: float           # Hz, error amp gain-bandwidth
    i_ss: float             # A, soft-start current
    i_ilim_rdson: float     # A, ILIM source current in RDS(on) mode at 25 C
    ilim_tempco: float      # 1/C, ILIM current tempco (tracks RDS(on))
    t_on_min: float         # s
    t_off_min: float        # s
    i_q: float              # A, input current, not switching
    en_on: float            # V, EN/UVLO enable threshold
    i_en_hyst: float        # A, EN/UVLO hysteresis current
    rt_constant: float      # ohm*Hz, RT = rt_constant / fsw


LM5145 = Controller(
    name="TI LM5145",
    vin_max=75.0,
    vcc=7.5,
    vref=0.8,
    r_pullup=1.5,
    r_pulldown=0.9,
    dead_time=14e-9,
    k_ff=15.0,
    ramp_valley=0.3,
    ea_gain_db=94.0,
    ea_gbw=6.5e6,
    i_ss=10e-6,
    i_ilim_rdson=200e-6,
    ilim_tempco=4500e-6,
    t_on_min=40e-9,
    t_off_min=140e-9,
    i_q=1.8e-3,
    en_on=1.2,
    i_en_hyst=10e-6,
    rt_constant=10_000e3 * 1e3,   # table fit: 25 kOhm -> 400 kHz, 100 kOhm -> 100 kHz
)


@dataclass(frozen=True)
class Mosfet:
    name: str
    vds_rating: float       # V
    rds_10v: float          # ohm typ @ VGS = 10 V, 25 C
    rds_10v_max: float      # ohm max @ VGS = 10 V, 25 C
    rds_low_vgs: Optional[float]   # V, second datasheet RDS(on) point (None if only 10 V given)
    rds_low: Optional[float]       # ohm typ at rds_low_vgs
    rds_low_max: Optional[float]   # ohm max at rds_low_vgs
    qg_10v: float           # C, total gate charge to 10 V
    qg_low_vgs: Optional[float]    # V, second gate-charge point
    qg_low: Optional[float]        # C at qg_low_vgs
    qgd: float              # C
    qgs: float              # C
    qg_th: float            # C, gate charge to threshold
    qoss: float             # C at vds_test
    vds_test: float         # V, condition for qoss / qgd
    vth: float              # V typ (at 250 uA)
    rg: float               # ohm, internal gate resistance typ
    vsd: float              # V, body diode forward voltage typ
    qrr: float              # C typ
    i_rr_test: float        # A, forward current for the qrr spec
    gfs: float              # S typ
    id_gfs: float           # A, drain current where gfs is specified
    rth_ja: float           # C/W, typical on 1 in^2 2 oz copper
    tj_max: float = 150.0
    notes: str = ""

    # ---- derived quantities -------------------------------------------------

    @property
    def k_sat(self) -> float:
        """Square-law constant k in Id = k (Vgs - Vth)^2, fitted so the
        transconductance matches the datasheet gfs: gfs = 2 sqrt(k Id)."""
        return self.gfs ** 2 / (4.0 * self.id_gfs)

    def plateau(self, i_d: float) -> float:
        """Miller plateau voltage at the actual switched current.

        This is the point of the TI app note: the plateau moves with drain
        current, so reading the typical value off the gate-charge curve
        (taken at the datasheet test current) overstates or understates the
        gate drive current and therefore the switching time."""
        return self.vth + (max(i_d, 0.0) / self.k_sat) ** 0.5

    def rds(self, vgs: float, worst_case: bool = False) -> float:
        """RDS(on) at 25 C for a given gate drive, linearly interpolated
        between the two datasheet points. Parts with only a 10 V spec get a
        10 % penalty at lower drive (assumption, flagged in the report)."""
        hi = self.rds_10v_max if worst_case else self.rds_10v
        if self.rds_low_vgs is None:
            return hi * (1.0 + 0.10 * max(0.0, (10.0 - vgs) / 2.5))
        lo = self.rds_low_max if worst_case else self.rds_low
        v0, v1 = self.rds_low_vgs, 10.0
        vgs = min(max(vgs, v0), v1)
        return lo + (hi - lo) * (vgs - v0) / (v1 - v0)

    def qg(self, vgs: float) -> float:
        """Total gate charge to vgs. Uses the second datasheet point when
        there is one, otherwise the slope above the Miller plateau."""
        if self.qg_low_vgs is not None:
            v0, q0 = self.qg_low_vgs, self.qg_low
            return q0 + (self.qg_10v - q0) * (vgs - v0) / (10.0 - v0)
        q_plateau_end = self.qgs + self.qgd
        v_pl = self.plateau(self.id_gfs)
        slope = (self.qg_10v - q_plateau_end) / (10.0 - v_pl)
        return self.qg_10v - slope * (10.0 - vgs)

    def qoss_at(self, vds: float) -> float:
        """Output charge scales roughly with sqrt(V) for a junction-dominated
        Coss (abrupt-junction approximation)."""
        return self.qoss * (vds / self.vds_test) ** 0.5


CSD18537NQ5A = Mosfet(
    name="CSD18537NQ5A",
    vds_rating=60.0,
    rds_10v=10e-3, rds_10v_max=13e-3,
    rds_low_vgs=6.0, rds_low=13e-3, rds_low_max=17e-3,
    qg_10v=14e-9, qg_low_vgs=None, qg_low=None,
    qgd=2.3e-9, qgs=4.7e-9, qg_th=3.3e-9,
    qoss=25e-9, vds_test=30.0,
    vth=3.0, rg=5.5, vsd=0.8, qrr=54e-9, i_rr_test=12.0,
    gfs=62.0, id_gfs=12.0, rth_ja=40.0,
    notes="Low Qgd: built to be the control (high-side) FET.",
)

CSD18563Q5A = Mosfet(
    name="CSD18563Q5A",
    vds_rating=60.0,
    rds_10v=5.7e-3, rds_10v_max=6.8e-3,
    rds_low_vgs=4.5, rds_low=8.6e-3, rds_low_max=10.8e-3,
    qg_10v=15e-9, qg_low_vgs=4.5, qg_low=7.3e-9,
    qgd=2.9e-9, qgs=3.3e-9, qg_th=2.3e-9,
    qoss=36e-9, vds_test=30.0,
    vth=2.0, rg=1.5, vsd=0.8, qrr=63e-9, i_rr_test=18.0,
    gfs=60.0, id_gfs=18.0, rth_ja=40.0,
    notes="Low RDS(on): built to be the sync (low-side) FET.",
)

CSD18509Q5B = Mosfet(
    name="CSD18509Q5B",
    vds_rating=40.0,
    rds_10v=1.0e-3, rds_10v_max=1.2e-3,
    rds_low_vgs=None, rds_low=None, rds_low_max=None,
    qg_10v=150e-9, qg_low_vgs=None, qg_low=None,
    qgd=17e-9, qgs=29e-9, qg_th=14.5e-9,   # qg_th not published: assumed Qgs / 2
    qoss=39e-9, vds_test=20.0,
    vth=1.8, rg=0.8, vsd=0.8, qrr=40e-9, i_rr_test=32.0,
    gfs=180.0, id_gfs=32.0, rth_ja=40.0,
    notes="40 V, huge die. Included to show why voltage derating rules it out.",
)


@dataclass(frozen=True)
class Inductor:
    name: str
    l: float                # H nominal
    tol: float              # fractional tolerance
    dcr: float              # ohm typ @ 25 C
    dcr_max: float
    isat_10: float          # A, 10 % inductance drop
    isat_20: float
    irms_40: float          # A, 40 C rise
    core_loss_ref: float = 0.08    # W at the reference point below (ESTIMATE, see report)
    core_ref_ripple: float = 1.5   # A pk-pk
    core_ref_fsw: float = 400e3    # Hz


XGL1060_682 = Inductor(
    name="Coilcraft XGL1060-682ME",
    l=6.8e-6, tol=0.20,
    dcr=11.0e-3, dcr_max=12.5e-3,
    isat_10=7.3, isat_20=12.7, irms_40=14.8,
)


@dataclass(frozen=True)
class Capacitor:
    name: str
    c: float                # F nominal
    v_rating: float         # V
    esr: float              # ohm
    dc_bias_factor: float   # remaining capacitance at the working voltage (ceramics)
    kind: str = "ceramic"
    ripple_rating: Optional[float] = None   # A rms


# Ceramic DC-bias factors are typical for X7R 1210 parts at the stated working
# voltage, read from manufacturer capacitance-vs-DC-bias curves. Check the
# exact curve for the part you order (Murata SimSurfing, TDK SEAT).
CIN_CER = Capacitor("TDK C3225X7R2A225K230AB (2.2 uF 100 V X7R 1210)", 2.2e-6, 100.0, 5e-3, 0.70)
CIN_BULK = Capacitor("Panasonic EEH-ZA1J470P (47 uF 63 V hybrid polymer)", 47e-6, 63.0, 40e-3, 1.0,
                     kind="polymer", ripple_rating=1.7)
COUT_CER = Capacitor("Murata GCM32ER71C226KE19L (22 uF 16 V X7R 1210)", 22e-6, 16.0, 3e-3, 0.65)
COUT_BULK = Capacitor("Panasonic 16SVPK100M (100 uF 16 V OS-CON)", 100e-6, 16.0, 27e-3, 1.0,
                      kind="polymer", ripple_rating=0.94)


@dataclass(frozen=True)
class FetPair:
    label: str
    hs: Mosfet
    ls: Mosfet


CANDIDATES = [
    FetPair("A: 18537 HS / 18563 LS (chosen)", CSD18537NQ5A, CSD18563Q5A),
    FetPair("B: 18563 on both sides", CSD18563Q5A, CSD18563Q5A),
    FetPair("C: 18537 on both sides", CSD18537NQ5A, CSD18537NQ5A),
    FetPair("D: 40 V 18509 on both sides", CSD18509Q5B, CSD18509Q5B),
]
CHOSEN = CANDIDATES[0]
