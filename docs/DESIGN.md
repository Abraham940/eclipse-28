# ECLIPSE-28 design notes

How every number in this design was chosen, what was checked, what went
wrong along the way, and what still has to be proven on the bench.
All values here come out of `eclipse28/` and `sim/`. If you change a part in
`eclipse28/parts.py`, rerun `make all` and every table and plot updates.

## Contents

1. Requirements
2. Topology and controller choice
3. Power stage sizing
4. MOSFET loss model and the plateau voltage
5. FET selection and derating
6. Control loop
7. Switching simulation
8. Things that went wrong (and what they taught)
9. Space considerations
10. What is not proven yet

---

## 1. Requirements

A small satellite with a 28 V unregulated bus. The battery charges in
sunlight and discharges in eclipse, so the bus swings with state of charge.
22 V to 34 V covers that swing with margin, which is where the project name
comes from.

| Parameter | Value |
|---|---|
| Input | 22 V to 34 V (28 V nominal) |
| Output | 5.0 V, 0 to 5 A |
| Switching frequency | 400 kHz |
| Output ripple | 1 % pk-pk (50 mV) |
| Load step | 2.5 A to 5 A, deviation under 3 % |
| Efficiency | 92 % at 28 V, 5 A |
| Thermal | 60 C conduction-cooled board, TJ under 110 C |
| Derating | MOSFET VDS 75 % (NASA EEE-INST-002), capacitor voltage 60 %, semiconductor TJ 110 C (GSFC PD-ED-1201) |
| Input UVLO | on at 20 V, off at 18 V |

## 2. Topology and controller choice

A synchronous buck: 5 V from 28 V is a duty cycle around 18 %, and 25 W
is far too much for a linear regulator or an asynchronous diode.

The controller is the TI LM5145, chosen for three reasons:

* **External FETs.** The whole point of the project is doing the FET loss
  analysis. An integrated-FET converter hides that.
* **Voltage mode with line feedforward.** The PWM ramp is VIN / 15, so the
  loop gain does not move with the bus voltage. That matters when the bus
  swings by 50 % over an orbit.
* **75 V input.** A 34 V bus with switching overshoot still sits under 80 %
  of its rating.

Forced PWM is selected (SYNCIN pulled to VCC). Fixed frequency at every load
keeps the EMI spectrum predictable, which is what a spacecraft EMC plan
wants, at the cost of light-load efficiency.

## 3. Power stage sizing

### Duty cycle and inductor ripple

$$
D = \frac{V_{out}}{V_{in}}, \qquad \Delta I_L = \frac{(V_{in} - V_{out})\,D}{L\, f_{sw}}
$$

With L = 6.8 uH, the ripple is 1.46 A at 22 V and 1.57 A at 34 V, about
30 % of full load. That is the usual compromise: more ripple means a smaller
inductor but more core loss and more output ripple.

### Inductor saturation

Two checks, at the worst ripple (34 V, inductance at -20 %):

$$
I_{pk,normal} = I_{out,max} + \frac{\Delta I_{L,max}}{2} = 5.98\ \text{A} \;<\; I_{sat,10\%} = 7.3\ \text{A}
$$

$$
I_{pk,fault} = 1.2\, I_{valley,trip} + \Delta I_{L,max} = 9.52\ \text{A} \;<\; I_{sat,20\%} = 12.7\ \text{A}
$$

The fault case is the converter sitting at its valley current limit. The 1.2
factor covers part-to-part spread in the low-side RDS(on) that sets the trip
point. Section 8 explains why this check exists.

### Output capacitors and ripple

Four 22 uF 16 V X7R ceramics (about 65 % of their capacitance left at 5 V
DC bias) plus one 100 uF OS-CON polymer.

The textbook ripple formula lumps everything into one C and one ESR:

$$
\Delta V \approx \frac{\Delta I_L}{8 f_{sw} C} + \Delta I_L \cdot ESR
$$

That is wrong for a mixed bank, because the two branches do not share the
ripple current equally. At 400 kHz the ceramic branch is far lower impedance,
so it carries most of the current. `design.output_ripple()` pushes the
triangular ripple current through the real bank impedance harmonic by
harmonic and gets **7.9 mV pk-pk** at 34 V. The switching simulation shows
8.4 mV. The spec is 50 mV.

### Input capacitors

$$
I_{C_{in},rms} = I_{out}\sqrt{D(1-D)} = 2.10\ \text{A rms at 22 V}
$$

Four 2.2 uF 100 V ceramics take most of it. The 47 uF 63 V hybrid polymer
damps the input filter and carries about a quarter of the ripple, 31 % of
its rating.

### Programming components

| Function | Equation | Value |
|---|---|---|
| Output divider | $V_{out} = 0.8\,(1 + R_6 / R_7)$ | 10 k / 1.91 k gives 4.988 V |
| Frequency | $R_T = 10^{10} / f_{sw}$ | 24.9 k gives 402 kHz |
| Soft start | $t_{ss} = C_{SS} \cdot 0.8\,\text{V} / 10\,\mu\text{A}$ | 47 nF gives 3.8 ms |
| UVLO | $R_3 = \Delta V / 10\,\mu\text{A}$, $R_4 = R_3 \cdot 1.2 / (V_{on} - 1.2)$ | 200 k / 12.7 k: on 20.1 V, off 18.1 V |
| Valley current limit | $R_{ILIM} = (I_{CL} - \Delta I_L/2) R_{DS(on),Q2} / 200\,\mu\text{A}$ | 221 ohm gives about 7.0 A |

The ILIM source current has a +4500 ppm/C tempco that tracks the FET's
RDS(on) tempco, so the current limit stays roughly constant with
temperature. That is why RDS(on) sensing works here without a shunt.

## 4. MOSFET loss model and the plateau voltage

`eclipse28/losses.py` computes 14 separate loss terms at every operating
point, and solves junction temperature and RDS(on) together (RDS(on) rises
about 34 % from 25 C to 100 C, which raises the loss, which raises the
temperature).

### Conduction

$$
I_{rms}^2 = I_{out}^2 + \frac{\Delta I_L^2}{12}, \qquad
P_{cond,HS} = I_{rms}^2 R_{DS(on),HS}\, D, \qquad
P_{cond,LS} = I_{rms}^2 R_{DS(on),LS}\,(1 - D)
$$

### High-side switching

The high-side FET turns on at the inductor valley current and turns off at
the peak current. During each transition the gate charges through
$Q_{gs2} = Q_{gs} - Q_{g(th)}$ (current transition) and then sits on the
Miller plateau while it supplies $Q_{gd}$ (voltage transition):

$$
I_{g,on} = \frac{V_{drv} - V_{pl}}{R_{pu} + R_{BST} + R_g}, \qquad
I_{g,off} = \frac{V_{pl}}{R_{pd} + R_g}
$$

$$
P_{sw} = \frac{1}{2} V_{in} I_{valley} \frac{Q_{gs2} + Q_{gd}}{I_{g,on}} f_{sw}
       + \frac{1}{2} V_{in} I_{peak} \frac{Q_{gs2} + Q_{gd}}{I_{g,off}} f_{sw}
$$

The pull-up (1.5 ohm) and pull-down (0.9 ohm) are different, and R_BST is
only in the turn-on path, so turn-on and turn-off are not symmetric.

### The plateau voltage

This is the point of the TI app note on synchronous buck efficiency. The
plateau voltage is not a constant: it is the gate voltage the FET needs to
carry the current it is switching. Reading it off the datasheet gate-charge
curve gives the plateau at the datasheet test current (12 A for the
CSD18537NQ5A), not at yours.

The model fits a square law to the datasheet transconductance:

$$
I_D = k (V_{GS} - V_{th})^2, \qquad g_{fs} = 2\sqrt{k I_D}
\;\Rightarrow\; k = \frac{g_{fs}^2}{4 I_{D,test}}
$$

$$
V_{pl}(I) = V_{th} + \sqrt{I / k}
$$

For the CSD18537NQ5A (gfs = 62 S at 12 A, Vth = 3.0 V) that gives 3.39 V
at the datasheet test current but 3.23 V at the 4.2 A valley and 3.27 V at
the 5.8 A peak.

![Plateau sensitivity](img/plateau_sensitivity.png)

What I expected to find was that a plateau error wrecks the total switching
loss. What the model actually shows is more useful. A higher plateau means
less gate current during turn-on (the driver is pulling against a higher
voltage) and more during turn-off (the gate discharges from a higher
voltage). So a 0.5 V plateau error moves the turn-on loss and the turn-off
loss by about 15 % each, in opposite directions, and the total barely moves.

Where it does matter: R_BST only slows the turn-on edge, and the FET
comparison involves parts with very different thresholds (3.0 V versus
2.0 V). Both depend on getting the split between turn-on and turn-off right,
not just the total.

One thing that confused me in simulation: the plateau seen at the gate
*pin* is higher (about 5.6 V) than the 3.2 V the model uses. The difference
is the drop across the FET's internal 5.5 ohm gate resistance while the gate
current flows. The model works with the internal gate voltage, which is the
one that matters.

### Everything else

$$
P_{C_{oss}} = \tfrac{1}{2}(Q_{oss,HS} + Q_{oss,LS}) V_{in} f_{sw}, \qquad
P_{Q_{rr}} = Q_{rr} V_{in} f_{sw}, \qquad
P_{dt} = V_{SD}(I_{valley} + I_{peak})\, t_{dt}\, f_{sw}
$$

$$
P_{gate} = (Q_{g,HS} + Q_{g,LS})\, f_{sw}\, V_{in}
$$

Note the gate drive term uses **VIN, not VCC**. The gate charge comes out of
the input through the controller's internal LDO, so the LDO burns the
difference. This is the term most hand calculations get wrong, and at 34 V
it is 0.30 W, bigger than the high-side conduction loss.

Inductor DCR (with copper tempco), an inductor core-loss estimate, capacitor
ESR, controller quiescent current and PCB copper complete the list.

### Results

![Efficiency](img/efficiency.png)
![Loss breakdown](img/loss_breakdown.png)

At 28 V and 5 A the model predicts **92.6 %** (92.1 % with every datasheet
max value), above the 92 % target. At 34 V it is 91.5 %. The breakdown shows
the classic buck trade-off: as VIN rises, the duty cycle falls, conduction
loss drops, and switching, Coss and gate drive loss grow.

**Assumptions flagged in the code:** the inductor core loss is an estimate
(use the Coilcraft loss calculator for the real number), Qrr is scaled
linearly from the datasheet test current, and Qoss is scaled with the
square root of voltage.

## 5. FET selection and derating

![FET comparison](img/fet_comparison.png)

Four candidate pairs, same board:

| Pair | 28 V, 5 A | 34 V, 5 A | Derating |
|---|---:|---:|---|
| A: CSD18537NQ5A HS / CSD18563Q5A LS | 92.58 % | 91.53 % | pass |
| B: CSD18563Q5A on both sides | 93.23 % | 92.23 % | pass |
| C: CSD18537NQ5A on both sides | 92.17 % | 91.14 % | pass |
| D: CSD18509Q5B (40 V) on both sides | 82.62 % | 79.77 % | **fails** |

**D** shows why derating comes first. Peak VDS with a 25 % overshoot
allowance is 42.5 V, and 75 % of 40 V is 30 V. Its huge die (1 mOhm,
150 nC) also makes it slow, so it would fail on temperature too.

**A versus B** is the interesting one, and it contradicts the usual rule of
thumb (low-Qgd part on top, low-RDS(on) part on the bottom). The hand model
says B is 0.65 points better, because the CSD18537NQ5A's 5.5 ohm internal
gate resistance costs more switching time than its lower Qgd saves.

The switching simulation disagreed with the size of that advantage:

| | A | B |
|---|---:|---:|
| SPICE efficiency, 28 V 5 A | 93.39 % | 93.56 % |
| SPICE efficiency, 34 V 5 A | 92.27 % | 92.32 % |
| Low-side gate bounce during HS turn-on | 0.98 V | 1.07 V |
| HS turn-on current spike (relative) | 1.0x | 1.6x |

So the efficiency gain is under 0.2 points, inside the model error, while B's
faster edge gives a 60 % larger turn-on current spike (more ringing and EMI)
and slightly more Cdv/dt bounce on the low-side gate, whose threshold is
only 2.0 V. **Pair A stays.** Both parts are in the same SON 5x6 package, so
the bench can swap Q1 and measure both (test T9). B's real advantage for a
flight design would be one part number instead of two, which halves the
radiation test effort.

### Derating table (worst case: 34 V, 5 A, max RDS(on), max DCR)

| Part | Parameter | Stress | Limit | |
|---|---|---:|---:|---|
| CSD18537NQ5A, CSD18563Q5A | VDS peak (25 % overshoot allowance) | 70.8 % | 75 % | pass |
| both FETs | VGS | 37.5 % | 60 % | pass |
| CSD18537NQ5A | TJ | 93.6 C | 110 C | pass |
| CSD18563Q5A | TJ | 87.8 C | 110 C | pass |
| LM5145 | VIN | 56.7 % | 80 % | pass |
| 2.2 uF 100 V input ceramics | voltage | 34 % | 60 % | pass |
| 47 uF 63 V input polymer | voltage | 54 % | 60 % | pass |
| 22 uF 16 V output ceramics | voltage | 31 % | 60 % | pass |
| 100 uF 16 V output polymer | voltage | 31 % | 60 % | pass |
| XGL1060-682 | peak at full load vs Isat(10 %) | 82 % | 100 % | pass |
| XGL1060-682 | peak at current limit vs Isat(20 %) | 75 % | 100 % | pass |

The VDS line is only as good as the 25 % overshoot assumption. That is
the single most important bench measurement (test T6).

## 6. Control loop

Voltage mode, so the plant is the LC filter. With line feedforward the
modulator gain times VIN is a constant 15 V/V. The output filter resonates at

$$
f_0 = \frac{1}{2\pi\sqrt{L\,C_{out}}} = 4.87\ \text{kHz}
$$

and the phase drops by close to 180 degrees through it, so the compensator
has to give back phase. A type III network (an integrator, two zeros and two
poles) does that:

![Compensation network](../hardware/compensation.png)

$$
f_{z1} = \frac{1}{2\pi R_8 C_{14}}, \quad
f_{z2} = \frac{1}{2\pi (R_6 + R_9) C_{16}}, \quad
f_{p1} \approx \frac{1}{2\pi R_8 C_{15}}, \quad
f_{p2} = \frac{1}{2\pi R_9 C_{16}}
$$

The plant is evaluated exactly: the ceramic and polymer branches are kept
separate, each with its own ESR, and the error amplifier has its real 94 dB
gain and 6.5 MHz bandwidth.

**First attempt (textbook placement):** both zeros near f0, pole 1 on the
polymer ESR zero to cancel it, pole 2 at fsw/2, crossover 40 kHz. Nominal
phase margin 53 degrees, but only **31 degrees** at the corner with low
inductance, low capacitance and low ESR. Polymer ESR moves a lot with
temperature and aging, so cancelling its zero is fragile.

**Final placement:** sweeping the placements showed the best worst case
comes from *not* cancelling the ESR zero, letting it add phase boost, and
putting both poles near fsw/2:

| | Value |
|---|---|
| Zeros | 2.36 kHz, 4.71 kHz |
| Poles | 196 kHz, 194 kHz |
| Crossover (nominal) | 31 kHz (fsw / 13) |
| Phase margin, nominal / worst of 17 corners | 78 / 62 degrees |
| Gain margin, nominal / worst | 19 / 13 dB |

![Bode plot](img/bode.png)

The corners cover load (0.5 A and 5 A), inductance +/-20 %, capacitance
-30 % / +10 % (tolerance plus DC bias) and polymer ESR x0.5 / x1.5.

## 7. Switching simulation

`sim/eclipse28.cir` is a full switching ngspice model:

* **MOSFETs:** VDMOS models fitted to the datasheets. A constant-current
  gate-charge test in SPICE reproduces Qgd and Qg within 5 % (header of
  `sim/models.lib`).
* **Controller:** behavioral model of the LM5145 control path. That covers
  the soft-started reference, the error amplifier with its real gain and
  bandwidth, the type III network, the VIN/15 feedforward ramp, 14 ns dead
  time, and the 1.5 / 0.9 ohm drivers.
* **Passives:** with their ESR and bias-derated capacitance.

### Model versus SPICE

![Model vs SPICE](img/sim_vs_model.png)

At 5 A the two agree within 0.1 points at all three input voltages. At 1 A the
hand model is 1.4 to 1.7 points pessimistic, mainly because it treats the
light-load turn-on more crudely than SPICE does. Two independent methods
agreeing at full load is the main evidence the loss model is right.

### Transient

![Startup and load step](img/sim_startup_step.png)
![Load step](img/sim_load_step.png)

| | Result | Spec |
|---|---:|---:|
| Startup overshoot | 1.5 % | |
| Load step 2.5 A to 5 A, undershoot | 1.44 % | 3 % |
| Load release 5 A to 2.5 A, overshoot | 1.33 % | 3 % |
| Output ripple, 34 V 5 A | 8.4 mV | 50 mV |

There is a slow tail after each step. It comes from the low-frequency zero
at 2.36 kHz (a pole-zero doublet), and it is why the steady-state
measurements in `run_sim.py` wait 0.6 ms after soft start.

### Switching edges

![Switch node](img/sim_switch_node.png)

The right panel shows dead time doing its job: the low side turns off, the
body diode carries the current for about 14 ns (the switch node sits at
-0.8 V), then the high side turns on.

### Ringing (qualitative only)

With 1 nH of power-loop inductance and nothing to damp it, SPICE predicts a
switch-node peak above 80 V at 34 V in. That number is not believable: a real
loop has capacitor ESR, skin effect and package losses that SPICE does not
know about. The trend is useful, though:

| Configuration | Relative peak |
|---|---|
| no R_BST, no snubber | 1.00 |
| R_BST 2.2 ohm | 0.91 |
| R_BST 4.7 ohm | 0.79 |
| R_BST 2.2 ohm + 2 ohm / 470 pF snubber | 0.74 (costs 0.12 W) |

So the board has an R_BST footprint (fitted at 2.2 ohm) and an unpopulated
snubber footprint. The real overshoot gets measured (test T6) and the fix is
chosen from data.

## 8. Things that went wrong (and what they taught)

**The inductor margin was checked against the wrong rating.** My first
parts list said the XGL1060-682 had "tons of margin" because its RMS rating
is 14.8 A. RMS current sets temperature rise. Saturation current is what
matters at the peak, and it is 7.3 A at 10 % drop. The derating code flagged
the fault case as failing, the formula behind that flag turned out to be
wrong too (it added the full ripple to the output current limit instead of
the valley trip point), and after fixing both the check is now two checks:
normal peak against Isat(10 %), and current-limit peak against Isat(20 %).

**The textbook ripple formula undercounted by about 2x** for the mixed
ceramic and polymer bank (section 3).

**Cancelling the ESR zero looked fine at nominal and failed at a corner**
(section 6). Checking only the nominal design would have shipped a loop with
31 degrees of margin.

**The "proper" FET pairing was not clearly better** (section 5). The rule of
thumb is a starting point, not an answer.

**A 50 V input bulk cap fails the 60 % voltage rule** at 34 V. The first parts
list had one. It is now 63 V.

## 9. Space considerations

This is a lab prototype with commercial parts. A flight version would change:

* **Radiation.** Commercial power MOSFETs have no single-event burnout
  rating, and SEB derating for power MOSFETs is usually much more severe than
  75 % of VDS. A flight design needs radiation-hardened FETs and a
  radiation-characterized controller, with heavy-ion test data for each.
* **Thermal.** In vacuum there is no convection. Every watt leaves through
  the board into the chassis, so the thermal path (vias under the FETs,
  copper to the mounting points) is designed, not assumed. The model uses a
  60 C conduction-cooled board.
* **EMI.** A spacecraft power bus has conducted-emission limits, so a flight
  version needs an input filter designed against them. That is out of scope
  here, and it is why forced PWM was chosen.
* **Parts.** Polymer capacitors and some MLCC types have specific space
  restrictions; the parts list here would go through a parts review.

## 10. What is not proven yet

Everything above is analysis and simulation. The bench has to confirm:

* real switch-node overshoot (sets whether the VDS derating holds)
* efficiency against the model at the 9 operating points
* loop crossover and phase margin (injection measurement)
* inductor and FET temperatures against the model

`bench/test-plan.md` lists each test, the pass criteria, and the equipment.
`bench/analyze_bench.py` turns the logged measurements into the
measured-versus-predicted plots.
