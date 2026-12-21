PY ?= python3

.PHONY: help install test analysis sim hardware all clean

help:
	@echo "make install    install the design package and test deps"
	@echo "make test       unit tests (plus SPICE checks if ngspice is installed)"
	@echo "make analysis   loss model, derating, control loop -> docs/img, docs/results.json"
	@echo "make sim        full ngspice suite -> docs/img, sim/results.json (about 3 min)"
	@echo "make hardware   BOM, netlist, schematic drawings"
	@echo "make all        everything above"

install:
	$(PY) -m pip install -e ".[test,hardware]"

test:
	$(PY) -m pytest -q

analysis:
	$(PY) -m eclipse28.report

sim:
	$(PY) sim/fit_models.py
	$(PY) sim/run_sim.py

hardware:
	$(PY) hardware/make_hardware.py

all: analysis sim hardware test

clean:
	rm -rf .pytest_cache build *.egg-info
	find . -name __pycache__ -prune -exec rm -rf {} +
