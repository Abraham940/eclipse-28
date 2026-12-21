# Bench test plan

Each test lists what it proves, how to run it, and what passes. Log results
into `bench/data/measurements.csv` (template in the same folder), then run
`python bench/analyze_bench.py` to get measured-versus-predicted plots.

## Equipment

- Bench supply, 0 to 40 V, at least 2 A (a 28 V, 5 A converter draws about 1 A in)
- Electronic load, at least 5 A, with a transient (step) mode
- Oscilloscope, at least 100 MHz, with a 10x probe and its **ground spring**
  (an alligator ground lead on the switch node turns 30 V into a picture of
  your probe lead's inductance)
- Two DMMs, one in each power path, measuring voltage at the board terminals
- Thermocouple or IR camera
- For T5: a frequency response analyzer, or a scope with a Bode mode and an
  injection transformer

## Bring-up order

Never power a new board straight to 28 V at full load.

1. **T0. Visual and resistance check.** VIN to PGND and VOUT to PGND must
   not be shorts. Check Q1 and Q2 orientation.
2. **T1. Low-voltage bias.** 12 V in, no load, current-limited supply at
   100 mA. VCC should be 7.5 V, PGOOD high, VOUT 4.99 V.
3. **T2. Raise to 22 V, then 28 V,** still with no load.
4. **T3. Add load in steps** of 1 A, watching FET temperature.

## Tests

| ID | Test | Method | Pass |
|---|---|---|---|
| T1 | Regulation | VOUT at 0, 2.5, 5 A at 22, 28, 34 V | 4.94 V to 5.04 V |
| T2 | UVLO | Ramp VIN up and down slowly | on at 19.5 to 20.5 V, off at 17.5 to 18.5 V |
| T3 | Efficiency | VIN, IIN, VOUT, IOUT at board terminals, 9 points (3 VIN x 1, 2.5, 5 A), after 10 min thermal soak | within 1 point of the model at 5 A |
| T4 | Output ripple | Scope at C6 with ground spring, 20 MHz bandwidth limit, 34 V 5 A | under 50 mV pk-pk |
| T5 | Loop gain | Inject across the 10 ohm resistor in the R6 path, sweep 100 Hz to 200 kHz, 28 V 5 A and 34 V 0.5 A | phase margin over 45 deg, gain margin over 10 dB |
| T6 | **Switch-node overshoot** | Scope at Q2 drain, ground spring to Q2 source, full bandwidth, 34 V 5 A | peak VDS under 42.5 V (25 % over VIN). If it fails, raise R_BST, then fit the snubber, and repeat |
| T7 | Load step | 2.5 A to 5 A and back at 1 A/us | deviation under 150 mV |
| T8 | Thermal | 34 V 5 A, 30 min, still air | Q1 case under 85 C (leaves margin for 60 C board in vacuum) |
| T9 | FET pair B | Replace Q1 with a CSD18563Q5A, repeat T3 and T6 | record only: compare against the SPICE prediction (under 0.2 points better, faster edge) |
| T10 | Current limit | Increase load until hiccup | trips at 6.5 to 8 A, recovers when the load is removed |

## Probing notes

- Measure efficiency with separate voltage sense wires at the board terminals.
  The voltage drop in a 1 m supply lead at 1 A is enough to move the result
  by a full point.
- Switch-node ringing frequency tells you the loop inductance: with the Coss
  of Q2 at the operating voltage, $L = 1 / ((2\pi f)^2 C)$. Write it down; it
  is the number that tells you how good your layout really is.
