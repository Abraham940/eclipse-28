# ECLIPSE-28

[![ci](https://github.com/Abraham940/eclipse-28/actions/workflows/ci.yml/badge.svg)](https://github.com/Abraham940/eclipse-28/actions/workflows/ci.yml)

A 28 V to 5 V, 5 A synchronous buck converter for small-satellite power
distribution. It covers MOSFET selection from a plateau-voltage loss model,
NASA-style derating, a type III control loop checked at every tolerance
corner, and a switching SPICE model fitted to the datasheets that checks the
hand analysis independently.

The name comes from the main design constraint: a satellite's 28 V bus sags
in eclipse as the battery discharges and rises in sunlight as it charges, so
the converter has to hold 5 V from 22 V to 34 V.

![Efficiency](docs/img/efficiency.png)

## Spec and results

| | Target | Result | Source |
|---|---|---|---|
| Input | 22 to 34 V | | |
| Output | 5.0 V, 5 A | 4.988 V set point | divider |
| Switching frequency | 400 kHz | 402 kHz | RT |
| Efficiency, 28 V 5 A | 92 % | **92.6 %** (92.1 % worst case) | loss model |
| Efficiency, 28 V 5 A, 25 C | | 93.4 % model, 93.4 % SPICE | both |
| Output ripple, 34 V 5 A | 50 mV | 8.4 mV | SPICE |
| Load step 2.5 to 5 A | 3 % | 1.4 % | SPICE |
| Phase margin, worst of 17 corners | 45 deg | 62 deg | loop model |
| Gain margin, worst | 10 dB | 13 dB | loop model |
| MOSFET VDS derating (EEE-INST-002) | 75 % | 71 % | derating check |
| Worst-case FET junction | 110 C | 94 C | loss model, 60 C board |

## How it was designed

1. **Loss model** (`eclipse28/losses.py`). 14 separate loss terms, with turn-on and
   turn-off handled separately. The Miller plateau voltage is computed at the
   actual switched current from the datasheet transconductance, not read off
   the gate-charge curve at the datasheet's test current. Junction temperature
   and RDS(on) are solved together.
2. **FET selection.** Four pairs compared on the same board. A 40 V part fails
   voltage derating on a 34 V bus before efficiency even matters.

   ![FET comparison](docs/img/fet_comparison.png)
3. **Derating** against NASA EEE-INST-002 (MOSFET VDS 75 %) and GSFC
   guidelines (capacitor voltage 60 %, junction 110 C). Working through it
   turned up two problems in my first parts list. See [what went wrong](docs/DESIGN.md#8-things-that-went-wrong-and-what-they-taught).
4. **Control loop.** A voltage-mode type III network with the controller's line
   feedforward. The plant is modeled exactly, with the ceramic and polymer
   capacitor branches kept separate, and checked at 17 tolerance corners.

   ![Bode plot](docs/img/bode.png)
5. **Switching SPICE** (`sim/`). An ngspice model with VDMOS MOSFET models
   fitted to the TI datasheets (gate charge and RDS(on) within 5 %) and a
   behavioral model of the LM5145 control path. At full load it agrees with
   the hand loss model within 0.1 points at all three input voltages.

   ![Model vs SPICE](docs/img/sim_vs_model.png)

![Load step](docs/img/sim_load_step.png)

## Schematic

![Power stage](hardware/schematic.png)

The full pin-by-pin connection list is in [hardware/netlist.md](hardware/netlist.md),
the parts list with the design reason for each part is in
[hardware/bom.csv](hardware/bom.csv), and the compensation network is in
[hardware/compensation.png](hardware/compensation.png).

Core parts: TI LM5145 controller, CSD18537NQ5A (high side) and CSD18563Q5A
(low side), Coilcraft XGL1060-682 6.8 uH, 4 x 2.2 uF 100 V + 47 uF 63 V in,
4 x 22 uF 16 V + 100 uF OS-CON out.

## Findings worth reading

Full write-up in [docs/DESIGN.md](docs/DESIGN.md). The short version:

- **The plateau voltage mostly moves loss between edges.** A 0.5 V plateau
  error shifts the turn-on and turn-off losses by about 15 % each, in opposite
  directions, so the total barely moves. That split still matters, because
  the bootstrap resistor that controls ringing only slows turn-on.
- **Gate drive loss is paid at VIN, not VCC.** The gate charge comes through
  the controller's internal LDO, so at 34 V it costs 0.30 W, five times the
  high-side conduction loss.
- **The textbook ripple formula undercounts by about 2x** for a mixed
  ceramic and polymer output bank.
- **Cancelling the output capacitor ESR zero gave 53 deg nominal but 31 deg
  at a corner.** Letting it add phase boost gave 62 deg worst case.
- **The "use different FETs top and bottom" rule of thumb barely held.** The
  hand model favored one part on both sides by 0.65 points. SPICE cut that to
  under 0.2 points and showed a 60 % larger turn-on current spike, so the
  mixed pair stays.
- **SPICE cannot tell you the ringing amplitude** without real layout
  parasitics and damping. It does show which fix helps more, so the board has
  a tunable bootstrap resistor and an optional snubber footprint. The bench
  measurement makes the final call.

## Status

| Stage | Status |
|---|---|
| Requirements, loss model, FET selection, derating | done |
| Control loop design | done |
| Switching SPICE validation | done |
| Schematic netlist and BOM | done |
| KiCad capture and 4-layer layout | next ([layout guide](hardware/layout-guide.md)) |
| Fab, assembly, bring-up | planned |
| Bench validation against the models | planned ([test plan](bench/test-plan.md)) |

When bench data comes in, it goes into `bench/data/measurements.csv`, and
`bench/analyze_bench.py` plots measured against predicted.

## Reproduce

```bash
pip install -e ".[test,hardware]"
sudo apt-get install ngspice     # for the SPICE parts

make test        # unit tests + SPICE model checks
make analysis    # loss model, derating, loop -> docs/img, docs/results.json
make sim         # full switching simulation suite (about 3 minutes)
make hardware    # BOM, netlist, schematic drawings
```

Every number in this README comes out of those scripts, so changing a part in
`eclipse28/parts.py` and rerunning `make all` updates everything.

## Layout

```
eclipse28/     design package: parts, spec, losses, sizing + derating, loop, report
sim/           ngspice netlist, fitted MOSFET models, simulation runner
hardware/      BOM, netlist, schematic drawings, layout guide
bench/         test plan, measurement template, analysis script
docs/          DESIGN.md, figures, results.json
tests/         pytest: physics, loss model, sizing, derating, loop, SPICE checks
```

## References

- TI LM5145 datasheet; TI CSD18537NQ5A, CSD18563Q5A, CSD18509Q5B datasheets
- Coilcraft XGL1060 datasheet
- TI application note on synchronous buck efficiency and the MOSFET plateau voltage
- NASA EEE-INST-002 (EEE parts selection, screening, qualification and derating)
- NASA GSFC Preferred Reliability Practice PD-ED-1201 (EEE parts derating)

## License

MIT
