# Learning Notes — Siemens PLC Conveyor (interview-ready concepts)

Each section: the concept, where it lives in this project, and a
question you should be able to answer out loud in 60 seconds.

## 1. Scan cycle — the PLC never waits
A PLC loops: read inputs → execute program → write outputs, every
~5–15 ms for a program this size. There is no `sleep()`; timers
(TON/TP) and edge memories remember across scans.
Project: simulator `step()` = one scan; logic is edge/timer based,
so it behaves identically at 50 ms sim step or 10 ms real scan.
Q: Why must timer/edge blocks be static instances (VAR), not temps?
(Their internal state must survive between scans.)

## 2. Seal-in latch + permissives + fault latch
Start button energises a latch that seals itself in; stop and
permissives sit in series so any of them breaks the seal. Faults
set a separate latch that only a deliberate reset clears — and
only when the cause is gone.
Project: ladder Networks 1–3; tests TP-01/02/10.
Q: Draw the motor seal-in rung from memory and explain what
happens on power loss and restoration. (Seal breaks; no restart.)

## 3. Fail-safe wiring convention (NC = "OK")
Stop, overload and E-stop circuits are wired normally-closed and
programmed as NO contacts reading TRUE = healthy. A broken wire
then looks exactly like a pressed stop — the safe direction.
Project: `Stop_PB_OK`, `Overload_OK`, `EStop_OK` in io-list.md.
Q: Why is a NO-wired E-stop input to a standard PLC input wrong
twice over? (Wire-break invisible + standard input isn't a safety
function.)

## 4. Safety: PL, categories, and where safety lives
ISO 13849-1 Performance Level (a–e) + architecture Category
(B/1/2/3/4): PL d / Cat 3 = dual channel, fault detection, single
fault doesn't lose the function. Safety belongs in a safety relay
or F-CPU driving STO/contactor — never in standard program, HMI
or Modbus. E-stop (ISO 13850) is a complementary measure, not a
replacement for guarding. Stop categories 0/1/2 from IEC 60204-1.
Project: docs/safety.md, risk table H1–H6; tests TP-05/06/18.
Q: Operator releases the E-stop and the line restarts by itself —
which requirements does that violate and how does your design
prevent it? (Unexpected restart; latched state + reset ≠ start.)

## 5. Edge detection and counting
A sensor blocked for 0.4 s spans ~40 scans. `R_TRIG` turns the
level into one pulse, so one product = one count at any scan rate
or belt speed. Counters are DInt (16-bit wraps in ~22 h at full
rate) and retentive across power cycles.
Project: ladder Network 6; tests TP-13/14.
Q: Your counter increments by ~40 per product — what's missing?

## 6. Jam detection & protection coordination
Blocked-sensor TON: healthy clear time L/v = 0.4 s, preset 2.0 s
(5× margin). Zero-speed switch catches belt slip/locked drum —
the case where no sensor ever blocks. Thermal overload (I²t) is
the independent backup: sim shows 1.75 s vs 43.7 s, which is why
process detection is primary.
Project: ladder Networks 9–11; tests TP-07/08/09/12.
Q: Jam timer too short / too long — what breaks each way?
(False trips on spacing/speed change vs pile-up damage.)

## 7. Reject tracking: timer vs queue vs encoder
TON delay (distance ÷ speed) is simple but wrong after a stop or
speed change. A product queue carries the defect verdict with the
product. An encoder shift-register tracks position in pulses —
the production standard when speed varies.
Project: ladder Network 7 (timer, limitation stated) vs SCL queue.
Q: Line stops with a defective product between inspection and
pusher, then restarts — which method still rejects correctly?

## 8. VFD basics: ramp, STO, thermal model
Drive ramps protect products and mechanics; STO (Safe Torque Off)
is the safety-rated power-removal input; the drive's thermal model
replaces the bimetal overload relay when parameterised with motor
nameplate data. Sizing: friction force → mechanical power →
service factor; gearbox torque rating often binds before kW does.
Project: requirements-architecture.md §4 (0.37 kW calc).
Q: Why a VFD instead of DOL contactor for a 0.37 kW conveyor?
(Ramp, speed setpoint, current readback, STO, diagnostics.)

## 9. HMI & alarm philosophy
Alarms state what happened + what to do, in classes (safety /
fault / warning / info) with different acknowledgement rules.
Trends (throughput, current, reject rate) catch drift before
downtime. Settings behind user levels; default passwords changed.
Project: docs/hmi-spec.md, alarm codes 100–160.
Q: Reject-not-confirmed: warning or line stop? (Process decision —
quality escape risk vs availability; make it configurable.)

## 10. Modbus for SCADA/MES
Register map with scaled integers (no float word-order traps),
32-bit counters, momentary command bits, range-checked setpoints,
CRC-16/Modbus, exception responses, silence on bad CRC. Commands
are requests through the same permissives as pushbuttons.
Project: modbus/modbus_sim.py; tests TP-17/18.
Q: Why must there be no Modbus bit that overrides the E-stop?
(Non-safety protocol, no PL, network = attack/failure surface.)

## 11. State machines in SCL vs ladder
CASE state machine makes illegal transitions impossible by
construction (no ESTOP→RUNNING path). Ladder seal-in is what
maintenance fault-finds fastest. Real TIA projects mix both;
function blocks (FB + instance DB) make the logic reusable per line.
Project: plc/FB_Conveyor.scl vs docs/ladder-logic.md table.
Q: When would you choose LAD, FBD, SCL, GRAPH on an S7-1200?

## 12. Simulation-first engineering (your differentiator)
Requirements → design docs → executable simulator → fault
injection → automated tests → hardware FAT with the same test
numbers. This is how you de-risk a build when you don't own the
rig yet, and it produces numbers (throughput, detection times)
you can defend line by line.
Q: "Have you programmed a real S7-1200?" — honest answer: "Logic
designed in ladder + SCL and proven in simulation with 18 tests;
TIA entry and hardware FAT are the next phase, test plan already
written." Never bluff past this line.

## German vocabulary for the interview
Steuerung (control), Not-Halt (E-stop), Schutztür (guard door),
Lichtschranke (photoelectric sensor), Frequenzumrichter (VFD),
Selbsthaltung (seal-in latch), Verriegelung (interlock/permissive),
Störung (fault), Quittierung (acknowledgement), Inbetriebnahme
(commissioning), Schaltschrank (control cabinet),
Leistungsschütz (contactor), Motorschutzschalter (motor protection
switch), Durchsatz (throughput), Ausschuss (rejects/scrap).
