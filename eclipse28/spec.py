"""ECLIPSE-28 requirements.

A small-satellite 28 V unregulated bus. The battery is charged in sunlight
and discharged in eclipse, so the bus swings with the battery state of
charge; 22 V to 34 V covers that swing with margin. The converter makes the
5 V payload rail.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Spec:
    vin_min: float = 22.0
    vin_nom: float = 28.0
    vin_max: float = 34.0
    vout: float = 5.0
    iout_max: float = 5.0
    fsw: float = 400e3
    ripple_pp_max: float = 0.01        # 1 % of Vout, peak to peak
    load_step: float = 2.5             # A (50 % of full load)
    load_step_dev_max: float = 0.03    # 3 % of Vout
    eff_target_full_nom: float = 0.92  # at 28 V, 5 A
    t_board: float = 60.0              # C, conduction-cooled board / baseplate
    tj_max_derated: float = 110.0      # C, GSFC PD-ED-1201 semiconductor guideline
    v_derate_fet: float = 0.75         # EEE-INST-002 MOSFET VDS derating factor
    v_derate_cap: float = 0.60         # GSFC capacitor voltage guideline
    uvlo_on: float = 20.0              # V, start switching above this
    uvlo_off: float = 18.0             # V, stop below this
    t_ss: float = 4e-3                 # s, soft start
    i_limit: float = 7.0               # A, output current limit target
    phase_margin_min: float = 45.0     # deg, all corners
    gain_margin_min: float = 10.0      # dB


SPEC = Spec()
