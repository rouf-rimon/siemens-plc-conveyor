# Siemens PLC Conveyor Automation — S7-1200 Inspection & Reject Line

[![CI](https://github.com/rouf-rimon/siemens-plc-conveyor/actions/workflows/ci.yml/badge.svg)](https://github.com/rouf-rimon/siemens-plc-conveyor/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/rouf-rimon/siemens-plc-conveyor)](https://github.com/rouf-rimon/siemens-plc-conveyor/releases) [![Licence: MIT](https://img.shields.io/badge/Licence-MIT-blue.svg)](LICENSE)

Industrial conveyor control designed the way a German machine builder would structure it: hardwired safety chain, S7-1214C standard program in ladder **and** SCL, KTP700 HMI spec, Modbus SCADA interface — with the complete control logic proven in a Python state-machine simulator and 18 automated tests.

> **Status: simulation + hardware-ready design phase.**
> Ladder (rung-by-rung), SCL function block, I/O list, HMI spec, safety concept, Modbus map, simulator and tests are complete.
> It has **not** been compiled in TIA Portal or run on physical hardware yet — that is the next phase, and no hardware claims are made until then. Every number below is labelled simulated.

![Simulated demo](docs/assets/demo.gif)

*Simulated demo — animation of the simulated state machine, not hardware footage.*

## Simulated results

![Simulated results](docs/assets/results.png)

*Simulated results plot — generated from the simulator, not measured on a PLC.*

| Metric | Value |
|---|---|
| Parts processed (simulated, 600 s shift) | 171 |
| Good / rejected (simulated) | 159 / 12 (7.0 % reject rate, matches the 7 % injected defect probability) |
| Throughput (simulated) | 17.1 parts/min |
| Faults during shift (simulated) | 0 |
| Jam response (simulated) | Detected after 4 s, `FAULT_JAM`, requires operator reset |
| E-stop response (simulated) | Immediate `FAULT_ESTOP`, no auto-restart |
| Unit tests | 18 passing (logic, safety, jam, reject, counters, Modbus) |

Reject handling is timed from the photo-eye, not from the inspection decision, so a part that passes inspection but is not ejected at the pusher position is impossible by construction — and a test proves it.

## Architecture

```
[Hardwired safety]  E-stop (NC, dual-channel) ──> safety relay ──> STO / contactor
                                                              │
                                                     status contact ──> PLC DI (diagnostics only)

[Standard program]  Sensors ──> S7-1214C ──> Motor contactor / pusher / stack light
                       │  ▲
                    HMI│  │Modbus TCP
                       ▼  │
                    KTP700 SCADA / MES
```

**The safety architecture is the point of this project.** The E-stop is *not* a PLC input that stops the motor in software. It is a dual-channel hardwired circuit through a safety relay (Pilz PNOZ s3 class) that removes power independently of the PLC, per IEC 60204-1 stop category 0. The PLC only *monitors* the safety relay so it can show `FAULT_ESTOP` on the HMI and refuse restart until the chain is healthy **and** the operator presses reset. No SIL/PL claim is made — that requires a risk assessment and validation (e.g. SISTEMA) which are listed as future work.

State machine: `IDLE → RUNNING → (INSPECT → REJECT) → RUNNING`, with `FAULT_JAM`, `FAULT_ESTOP`, `FAULT_SENSOR` and `FAULT_MOTOR` latching until reset.

## What's in the repo

| Path | Contents |
|---|---|
| `plc/ladder_program.md` | Rung-by-rung ladder (KOP) with addresses — seal-in, interlocks, timers, counters |
| `plc/scl/` | SCL function block `FB_Conveyor` + `OB1` call — the same logic, structured text |
| `plc/io_list.md` | Complete I/O list (DI/DO/AI) with signal types and fail-safe choices (NC vs NO) |
| `hmi/hmi_spec.md` | KTP700 screens, tags, alarms, user levels |
| `docs/safety_concept.md` | Safety architecture, stop categories, what is *not* claimed |
| `docs/modbus_register_map.md` | Modbus TCP register map for SCADA/MES |
| `sim/` | Python state-machine twin, fault injection, throughput simulation |
| `tests/` | 18 unit tests, run in CI on every push |
| `docs/bringup_plan.md` | TIA Portal build + PLCSIM + hardware commissioning steps |

## Quick start

No dependencies beyond Python 3.10+:

```bash
git clone https://github.com/rouf-rimon/siemens-plc-conveyor.git
cd siemens-plc-conveyor
python3 -m unittest discover -s tests -v   # 18 tests
python3 sim/conveyor_sim.py                 # simulated 600 s shift
```

## How to build it in TIA Portal

1. New project → add CPU **1214C DC/DC/DC (6ES7 214-1AG40-0XB0)**, firmware V4.6+.
2. Set IP 192.168.0.10/24, enable web server off, protection level: full access (lab only).
3. Create tag table from `plc/io_list.md` (exact addresses given).
4. Add FC/FB from `plc/scl/FB_Conveyor.scl` (external source → generate blocks), call it in OB1 as shown in `plc/scl/OB1.scl`.
5. Alternatively build the ladder version rung-by-rung from `plc/ladder_program.md` — both implement identical logic; the simulator tests that logic.
6. Start **PLCSIM**, download, force inputs per the test table in `docs/bringup_plan.md` (17 checks: start/stop, jam, E-stop, reject timing, counters).
7. Add KTP700 HMI per `hmi/hmi_spec.md`, connect tags, download to PLCSIM/HMI simulation.

## Hardware bring-up roadmap

Full step-by-step with exact BOM and per-step expected results: [docs/bringup_plan.md](docs/bringup_plan.md). Summary:

| Step | Action | Pass criterion |
|---|---|---|
| 1 | Wire 24 V PSU, CPU, safety relay, E-stop (dual-channel NC) | Safety relay energises only with E-stop released and reset pressed |
| 2 | I/O checkout: force each DI, toggle each DO with a meter, no motor | Every tag in `io_list.md` matches the field device |
| 3 | Motor via contactor, unloaded, current-limited supply | Start/stop seal-in works; E-stop drops contactor with PLC in STOP |
| 4 | Photo-eye + inspection sensor alignment | Part detection at 17 parts/min without double-count |
| 5 | Pusher timing calibration | Reject lands in bin at min/max belt speed |
| 6 | Fault drills: jam, sensor disconnect, E-stop during reject | Correct latched fault + HMI alarm each time, no auto-restart |
| 7 | 8 h soak run with part counter vs manual count | Count error 0, no nuisance faults |

BOM (planned): S7-1214C, KTP700 Basic, Pilz PNOZ s3, 24 V/5 A PSU, conveyor + 24 V gearmotor, photo-eye, inductive sensor, pneumatic pusher + valve, stack light, E-stop, pushbuttons, enclosure + terminals.

## Roadmap

- [ ] Build in TIA Portal, PLCSIM test table signed off with screenshots
- [ ] Hardware commissioning per bring-up plan, publish measured cycle time
- [ ] Risk assessment + SISTEMA calculation for the safety function
- [ ] OPC UA server on the CPU as an alternative to Modbus
- [ ] Link to smart-energy-monitor: Modbus energy data on the same HMI

## Licence and contributing

MIT — see [LICENSE](LICENSE). Contributions welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

Siemens, SIMATIC, S7-1200 and TIA Portal are trademarks of Siemens AG. This is an independent educational project, not affiliated with or endorsed by Siemens.
