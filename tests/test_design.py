import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eclipse28.compensation import design as comp_design, loop_gain, margins, nominal_plant, robustness
from eclipse28.design import derating_table, size
from eclipse28.losses import operating_point, ripple_current
from eclipse28.parts import CANDIDATES, CSD18537NQ5A, CSD18563Q5A, LM5145, XGL1060_682
from eclipse28.spec import SPEC


# ------------------------------------------------------------------- physics

def test_ripple_formula():
    # (34 - 5) * (5/34) / (6.8u * 400k)
    assert ripple_current(34, 5, 6.8e-6, 400e3) == pytest.approx(1.568, rel=1e-3)


def test_plateau_matches_datasheet_transconductance():
    fet = CSD18537NQ5A
    i, dv = fet.id_gfs, 1e-4
    # numerical dId/dVgs at the datasheet test current must equal gfs
    v = fet.plateau(i)
    k = fet.k_sat
    gfs = (k * (v + dv - fet.vth) ** 2 - k * (v - dv - fet.vth) ** 2) / (2 * dv)
    assert gfs == pytest.approx(fet.gfs, rel=1e-3)
    # the plateau moves with current
    assert fet.plateau(4.0) < fet.plateau(12.0)


def test_rds_interpolation_hits_datasheet_points():
    assert CSD18563Q5A.rds(4.5) == pytest.approx(8.6e-3)
    assert CSD18563Q5A.rds(10.0) == pytest.approx(5.7e-3)
    assert CSD18537NQ5A.rds(6.0, worst_case=True) == pytest.approx(17e-3)


# ---------------------------------------------------------------- loss model

def test_meets_efficiency_target():
    op = operating_point(SPEC.vin_nom, SPEC.iout_max)
    assert op.efficiency >= SPEC.eff_target_full_nom


def test_losses_positive_and_consistent():
    op = operating_point(28, 5)
    assert all(v >= 0 for v in op.losses.values())
    assert op.p_out + op.p_loss == pytest.approx(op.p_out / op.efficiency)


def test_worst_case_is_worse():
    assert operating_point(34, 5, worst_case=True).efficiency < operating_point(34, 5).efficiency


def test_gate_drive_loss_scales_with_vin_not_vcc():
    a = operating_point(22, 5).losses["Gate drive (from VIN)"]
    b = operating_point(34, 5).losses["Gate drive (from VIN)"]
    assert b / a == pytest.approx(34 / 22, rel=0.02)


def test_switching_loss_grows_with_vin_conduction_shrinks():
    lo, hi = operating_point(22, 5), operating_point(34, 5)
    assert hi.losses["HS switching off"] > lo.losses["HS switching off"]
    assert hi.losses["HS conduction"] < lo.losses["HS conduction"]


def test_thermal_solution_converged_and_in_limit():
    op = operating_point(34, 5, worst_case=True)
    assert SPEC.t_board < op.tj_hs < SPEC.tj_max_derated
    assert SPEC.t_board < op.tj_ls < SPEC.tj_max_derated


# ---------------------------------------------------------------- component sizing

def test_programming_components():
    d = size()
    assert d.vout_actual == pytest.approx(5.0, abs=0.025)
    assert d.fsw_actual == pytest.approx(SPEC.fsw, rel=0.01)
    assert d.vin_on_actual == pytest.approx(SPEC.uvlo_on, abs=0.3)
    assert d.vin_off_actual == pytest.approx(SPEC.uvlo_off, abs=0.3)
    assert 6.5 < d.i_limit_25c < 7.5
    assert d.t_on_min_actual > 2 * LM5145.t_on_min      # duty never below the minimum on-time


def test_output_ripple_in_spec_and_textbook_underestimates():
    d = size()
    assert d.v_ripple_out < SPEC.ripple_pp_max * SPEC.vout
    textbook = d.ripple_max / (8 * SPEC.fsw * d.c_out_eff) + d.ripple_max * d.esr_out
    assert d.v_ripple_out > 1.5 * textbook   # the lumped formula misses most of it


def test_inductor_saturation_checks():
    d = size()
    assert d.i_peak_normal < XGL1060_682.isat_10
    assert d.i_peak_limit < XGL1060_682.isat_20


# ---------------------------------------------------------------- derating

def test_chosen_design_passes_all_derating():
    failed = [(c.part, c.parameter) for c in derating_table() if not c.passed]
    assert failed == []


def test_40v_fet_fails_derating():
    pair_d = CANDIDATES[3]
    assert pair_d.hs.vds_rating == 40
    failed = {c.parameter for c in derating_table(pair=pair_d) if not c.passed}
    assert "VDS peak" in failed


# ---------------------------------------------------------------- control loop

def test_loop_margins_all_corners():
    c, _ = comp_design()
    nom = margins(loop_gain(c, nominal_plant()))
    assert 20e3 < nom.fc < 50e3
    assert nom.phase_margin > 60
    for plant, m in robustness(c):
        assert m.phase_margin > SPEC.phase_margin_min, plant.label
        assert m.gain_margin > SPEC.gain_margin_min, plant.label


# ---------------------------------------------------------------- SPICE (optional)

needs_ngspice = pytest.mark.skipif(not shutil.which("ngspice"), reason="needs ngspice")


@needs_ngspice
def test_spice_models_match_datasheets():
    proc = subprocess.run([sys.executable, str(ROOT / "sim" / "fit_models.py")],
                          capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stdout + proc.stderr


@needs_ngspice
def test_spice_efficiency_matches_model():
    proc = subprocess.run([sys.executable, str(ROOT / "sim" / "run_sim.py"), "--quick"],
                          capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stdout + proc.stderr
