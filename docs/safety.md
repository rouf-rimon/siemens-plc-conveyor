# Safety Logic — Concept Design (not a certification)

> **Honest scope:** this is a safety *concept* design by a student
> engineer, following the structure of the real standards. It is
> **not** a certified safety function, no PL has been verified in
> SISTEMA, and no physical machine exists yet. A production build
> needs a documented risk assessment, SISTEMA/verified calculation,
> validation testing, and sign-off by a competent person. Being
> able to say exactly that is itself a professional skill.

## Standards framework

| Standard | Role here |
|---|---|
| EN ISO 12100 | Risk assessment method: identify hazards, estimate risk, reduce by design → guarding → information |
| EN ISO 13849-1 | Performance Level (PL a–e) of safety-related control functions; architecture categories B/1/2/3/4 |
| IEC 60204-1 | Electrical safety of machinery: stop categories, prevention of unexpected restart, E-stop requirements |
| EN ISO 13850 | E-stop design principles (complementary protective measure — **not** a substitute for guarding) |
| EN 61496 / IEC 62046 | Presence-sensing devices (only if light curtains added later) |

Stop categories (IEC 60204-1): **0** = immediate power removal,
**1** = controlled stop then power removal, **2** = controlled
stop, power remains. This design: normal stop = category 1 style
(VFD ramp), E-stop = STO immediately (category 0) because a 3 m
belt at 0.5 m/s has negligible stored energy and no process need
for a controlled E-stop ramp — a decision to re-examine if product
stability ever demanded category 1 with a safety-rated delay.

## Safety functions

| SF | Function | Concept architecture | Target |
|---|---|---|---|
| SF-01 | E-stop stops drive | Dual-channel NC E-stop → safety relay (SIRIUS 3SK1) or F-CPU (1214FC + F-DI) → G120C STO + contactor with EDM feedback monitoring | PL d, Category 3 |
| SF-02 | Guard opening stops drive | Safety-rated guard switch (dual-channel / coded) → same safety relay/F-CPU → STO | PL d, Category 3 |
| SF-03 | Prevention of unexpected restart | Manual reset device with view of the line; reset ≠ start; seal-in broken by any stop/fault/power loss | PL d (via SF-01/02 logic) |
| SF-04 | Safe standstill for jam clearing | E-stop + lockout point; jam clearing is a manual task under LOTO procedure, not a "jog with guard open" mode in this design | Procedural + SF-01 |

Category 3 / PL d concept means: dual channel, fault detection
(cross-short, discrepancy monitoring in the relay/F-CPU), a single
fault does not lose the safety function, and outputs are monitored
(contactor EDM feedback loop). The standard PLC program, HMI and
Modbus are **outside** the safety function — they monitor status
contacts for display only. Any design where an E-stop only sets a
bit in a standard program is wrong, and explaining why is a
classic interview discriminator.

```mermaid
flowchart LR
  ES[E-stop<br/>2x NC contacts] --> CH1[Channel 1]
  ES --> CH2[Channel 2]
  GD[Guard switch<br/>dual channel] --> SR
  CH1 --> SR[Safety relay 3SK1<br/>or 1214FC F-CPU<br/>discrepancy + cross-short<br/>monitoring]
  CH2 --> SR
  RST[Manual reset<br/>with line view] --> SR
  SR --> STO1[G120C STO input]
  SR --> K1[Contactor K1<br/>+ EDM feedback]
  K1 -. feedback .-> SR
  SR -. status contact .-> PLC[S7-1214C standard program<br/>display + sequencing only]
```

Alternative build: **1214FC F-CPU** with F-DI module and safety
program in TIA (F-LAD/FBD) replaces the relay — fewer components,
better diagnostics, higher engineering cost. Both are documented
because German machine builders use both; the BOM prices the relay
version, the FC CPU is the upgrade line.

## Risk assessment table (extract, ISO 12100 method)

Risk estimate: S = severity (1 slight, 2 serious), F = frequency/
exposure (1 seldom, 2 often), P = possibility of avoidance
(1 possible, 2 scarcely) → PLr per ISO 13849-1 risk graph.

| # | Hazard | S/F/P | PLr | Risk reduction (in priority order) | Residual |
|---|---|---|---|---|---|
| H1 | Entanglement / drawing-in at drive drum nip point | S2 F1 P1 | PL c–d | Fixed guard over drum (design), guard switch SF-02, E-stop SF-01, warning label | Low; guard removal needs tool |
| H2 | Unexpected restart while clearing a jam | S2 F2 P1 | PL d | SF-03 manual reset + separate start, seal-in breaks on fault, LOTO procedure for jam clearing | Low if procedure followed |
| H3 | Pusher striking hand in reject zone | S1 F2 P1 | PL b–c | Fixed tunnel guard over pusher zone, pusher force limited by air pressure regulator, E-stop within reach | Low |
| H4 | Electrical: contact with 400 V drive terminals | S2 F1 P1 | PL c | Panel to IEC 60204-1: IP54, disconnect switch with lock, finger-safe terminals, discharge warning (VFD DC bus) | Low |
| H5 | Product ejection after jam release | S1 F1 P1 | PL a–b | Guide rails, jam detection stops line in 1.75 s before pile-up pressure builds (sim result) | Low |
| H6 | Noise / repetitive manual handling at reject bin | S1 F2 P2 | — | Bin at ergonomic height, noise is low for belt conveyor; information in manual | Low |

## What validation would look like (hardware phase)

1. SISTEMA calculation for SF-01/02 with real component data
   (B10d, MTTFd, DC, CCF checklist) — verify PL d is achieved.
2. Fault-injection tests: short one E-stop channel, weld-simulate
   contactor feedback, open guard at speed, power-cycle restart
   test — each must fail safe.
3. Proof-test interval defined in the manual (E-stop function
   test), reset device location verified for line visibility.
4. Technical file: risk assessment, schematics, calculations,
   validation report, manual — the CE machinery file structure.

## Simulator correspondence

The Python simulator models the *sequencing consequences* of the
safety design (E-stop latches same-scan, no auto-restart, reset
then fresh start, guard fault, Modbus cannot override) — tests
TP-03, TP-05, TP-06, TP-18. It does not and cannot validate the
hardware safety function; that distinction is kept explicit
everywhere in this repo.
