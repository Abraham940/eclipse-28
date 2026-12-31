"""Tests for the gate-charge run in sim/fit_models.py. ngspice is replaced by
a stand-in, so these run on machines that do not have it."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim"))

import fit_models  # noqa: E402

GOOD = "t1 = 1.0e-05\nt2 = 1.2e-05\ntq = 1.5e-05\n"
ABORTED = "doAnalyses: TRAN:  Timestep too small\nrun simulation(s) aborted\n"


def test_gate_charge_retries_without_gear_when_the_run_aborts(monkeypatch):
    # ngspice 45.2 aborts this circuit with method=gear; 42 aborts without it
    decks = []

    def fake(deck):
        decks.append(deck)
        return ABORTED if "method=gear" in deck else GOOD

    monkeypatch.setattr(fit_models, "_run", fake)
    qgd, qg = fit_models.gate_charge("CSD18537NQ5A", 12.0)
    assert (qgd, qg) == pytest.approx((2e-9, 14e-9))
    assert len(decks) == 2


def test_gate_charge_keeps_gear_when_it_works(monkeypatch):
    decks = []
    monkeypatch.setattr(fit_models, "_run", lambda deck: decks.append(deck) or GOOD)
    fit_models.gate_charge("CSD18537NQ5A", 12.0)
    assert len(decks) == 1 and "method=gear" in decks[0]


def test_gate_charge_shows_ngspice_output_when_every_method_fails(monkeypatch):
    monkeypatch.setattr(fit_models, "_run", lambda deck: ABORTED)
    with pytest.raises(RuntimeError, match="Timestep too small"):
        fit_models.gate_charge("CSD18537NQ5A", 12.0)
