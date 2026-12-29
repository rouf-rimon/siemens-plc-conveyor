# Test Plan

Two layers: **simulation tests** (done, passing, executable) and
**hardware FAT/SAT tests** (same TP numbers, physical checks in
the build phase). Keeping one numbering across both is deliberate:
the FAT sheet is the sim test list with a multimeter added.

## Simulation tests — `python3 -m unittest discover -s tests -v`

18 tests, all passing (0.5 s). Each maps to a requirement in
requirements-architecture.md.

| ID | Test | Requirement | Result |
|---|---|---|---|
| TP-01 | Start seal-in holds after button release; stop ramps to IDLE | FR-01 | Pass |
| TP-02 | Start blocked with guard open / downstream not ready / overload tripped / E-stop pressed | FR-02 | Pass |
| TP-03 | Guard opened while running → FAULT 130 | FR-08 | Pass |
| TP-04 | Downstream loss → controlled stop, alarm 140 | FR-08 | Pass |
| TP-05 | E-stop stops motor same scan, belt speed 0 | FR-03 | Pass |
| TP-06 | No auto-restart: release alone, start alone both fail; reset → IDLE; fresh start → RUNNING | FR-03 | Pass |
| TP-07 | Blocked-sensor jam at PE2 detected ≤ 2.0 s timer, line latched JAMMED | FR-06 | Pass (1.75 s wedge-to-stop) |
| TP-08 | No false jam in 5 min normal running | FR-06 | Pass |
| TP-09 | Belt slip → zero-speed jam in 1.0 s | FR-06 | Pass |
| TP-10 | Jam reset refused until cleared; then reset + start recovers | FR-06 | Pass |
| TP-11 | Overload contact opens → FAULT 110 | FR-07 | Pass |
| TP-12 | Jam detection disabled: thermal overload still trips (~44 s) — backup protection proof | FR-07 | Pass |
| TP-13 | Counting conservation after flush: spawned = good + reject, in-count exact (500 products) | FR-04 | Pass |
| TP-14 | Slow belt, sensor blocked many scans → still one count per product | FR-04 | Pass |
| TP-15 | 0 % defects → 0 rejects; 100 % defects → all rejected, 0 good, no reject-confirm alarms | FR-05 | Pass |
| TP-16 | Steady-state rolling throughput within 10 % of theory (48 vs 47.5 /min) | FR-04/09 | Pass |
| TP-17 | Modbus CRC known-vector, RTU roundtrip, corrupted frame → silence | FR-10 | Pass |
| TP-18 | Modbus start during E-stop refused; setpoint range checking | FR-10/03 | Pass |

## Hardware FAT (build phase, same TP numbers + physical checks)

| ID | Physical check |
|---|---|
| TP-01/02 | Pushbutton wiring, NC stop wire-break test (pull terminal → line stops / cannot start) |
| TP-03 | Guard switch actuation at speed, STO response, fault latch |
| TP-05/06 | E-stop dual-channel fault injection (bridge one channel → relay detects discrepancy, no restart), power-cycle restart test |
| TP-07/09 | Wedge a test product at PE2; slacken belt for zero-speed; time detection with stopwatch vs 2.0 s / 1.0 s presets |
| TP-11/12 | VFD thermal model parameter check vs motor nameplate (In, service factor); do **not** stall-test a real motor to prove it |
| TP-13–15 | Run 100 marked products (10 marked defective): counts must reconcile exactly |
| TP-17/18 | Modbus poll from laptop (Modbus Poll / QModMaster), register values vs HMI |
| — | Insulation/earth continuity, panel labelling, E-stop proof-test procedure written into manual |

## Entry/exit criteria

Simulation phase exit: all 18 tests green, results report numbers
reproducible from `simulator/conveyor_sim.py`. Hardware phase
entry: TIA compile clean, panel wired to io-list.md, safety
SISTEMA calc reviewed. Exit: FAT table signed, punch list closed.
