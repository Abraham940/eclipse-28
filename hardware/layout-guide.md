# Layout guide

Buck converters usually die in layout, not in the schematic. This is the
checklist to work through in KiCad, in order. Each item says why it matters,
so you can defend every placement decision.

Stack-up: 4 layers, 1.6 mm, 2 oz outer copper.

| Layer | Use |
|---|---|
| L1 (top) | Power stage, controller, all components |
| L2 | Solid PGND plane, unbroken under the power stage |
| L3 | Signal and VOUT / VIN pours |
| L4 (bottom) | PGND pour, thermal spreading |

## 1. The hot loop first

The input ceramics (C1-C4), Q1 and Q2 form the loop whose current switches
on and off every cycle. Its inductance sets the switch-node ringing, and
ringing sets the real VDS stress.

- [ ] Place C1-C4, Q1 and Q2 before anything else, as a tight group
- [ ] Put at least one 2.2 uF ceramic within 2 mm of the Q1 drain and Q2 source
- [ ] Return the loop on L2, directly underneath: the return current flows
      under the forward path and the two magnetic fields cancel
- [ ] Target loop area under about 20 mm^2 (roughly 1 nH)
- [ ] C5 (bulk polymer) can sit farther away. It is not in the hot loop

## 2. Switch node

The SW copper carries a 34 V, 400 kHz square wave. It is the strongest noise
source on the board.

- [ ] Keep the SW pour only as big as the current needs (Q1 source, Q2 drain, L1 pad)
- [ ] No sensitive traces (FB, COMP, RT, SS) under or next to SW on any layer
- [ ] Leave room for the snubber footprint (R12, C17) between SW and PGND, right at Q2

## 3. Gate drive

- [ ] HO and LO traces short and at least 0.3 mm wide
- [ ] Route HO directly over its return (SW), and LO over its return (PGND).
      The gate loop is a current loop too
- [ ] C12 (bootstrap) and R1 (R_BST) next to the BST and SW pins of U1
- [ ] C11 (VCC) within 2 mm of the VCC and PGND pins

## 4. Grounds

- [ ] AGND for RT, SS, FB divider bottom, UVLO divider, comp network
- [ ] Join AGND to PGND at one point near U1 (the exposed pad works)
- [ ] No power current flows through AGND copper

## 5. Feedback

- [ ] R6, R7 and the type III network next to U1, not next to the output
- [ ] Take the VOUT sense from the output capacitors with its own trace, not
      from the inductor pad
- [ ] Add a 10 ohm resistor footprint in series with R6 on the VOUT side, with
      two test points across it. This is the injection point for the loop
      measurement (test T5). Fit 0 ohm when not measuring

## 6. Current sense

- [ ] R5 (ILIM) connects to the SW node at the Q2 drain pad, Kelvin style.
      RDS(on) sensing only works if the sense trace sees the FET's own
      voltage, not the voltage across shared copper

## 7. Thermal

On a spacecraft there is no air; heat leaves through the board.

- [ ] Fill the Q1 and Q2 drain pads with thermal vias (0.3 mm drill, 1 mm pitch)
      down to L2 and L4
- [ ] Copper pours on L4 under both FETs and L1
- [ ] Two mounting holes tied to PGND for the conduction path to a baseplate

## 8. Test points

TP1 VIN, TP2 SW (with a ground spring point right next to it for the scope
probe), TP3 VOUT (same), TP4 COMP, TP5 PGND, TP6 the loop injection pair.

## Review before ordering

- [ ] DRC clean
- [ ] Every item above checked
- [ ] Compare the hot loop against the TI LM5145 EVM layout
- [ ] Ask someone else to look at it
