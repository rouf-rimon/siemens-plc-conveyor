# Siemens PLC Conveyor Automation — S7-1200 Inspection & Reject Line

Industrial conveyor control designed the way a German machine
builder would structure it: hardwired safety chain, S7-1214C
standard program in ladder **and** SCL, KTP700 HMI spec, Modbus
SCADA interface — with the complete control logic proven in a
Python state-machine simulator and 18 automated tests.

> **Status: simulation + hardware-ready design phase.**
> Ladder (rung-by-rung), SCL function block, I/O list, HMI spec,
> safety concept, Modbus map, simulator and tests are complete.
> It has **not** been compiled in TIA Portal or run on physical
> hardware yet — that is the next phase, and no hardware claims
> are made until then. Every number below is labelled simulated.

## Simulated results

| Metric | Value |
|---|---|
| Throughput, steady state (rolling 60 s) | 48.0 good products/min (theory 47.5 at 50/min infeed, 5 % defects) |
| Belt capacity vs infeed | 85.7/min ceiling → line is infeed-limited, 42 % headroom |
| 10 min run | 500 in, 479 good, 21 rejected — counting conservation exact |
| Jam detection (product wedged at sensor) | 1.75 s wedge-to-stop (2.0 s blocked-sensor timer) |
| Belt-slip detection (zero-speed switch) | 1.0 s |
| E-stop | Motor off same scan; no auto-restart (reset + fresh start required) |
| Overload backup (jam detection disabled, test only) | Thermal trip in 43.7 s — ~25× slower, hence backup only |
| False jams / reject escapes | 0 / 0 across all scenarios incl. 100 %-defect run |
| Tests | **18/18 passing** (`python3 -m unittest discover -s tests -v`) |

Full analysis: [docs/results-report.md](docs/results-report.md) ·
raw data: `data/sim_results.json`

## The line

```
 infeed        PE1      PE2 + vision     pusher      PE3     downstream
  ───►  ┌──────────────────────────────────────────────────────┐  ───►
        │  entry    inspection       reject      exit count    │
        │  count    trigger          diverter    (good only)   │
        └──────────────────────────────────────────────────────┘
                              │ defective ▼ reject bin (PE4 confirm)
```
3.0 m belt, 0.5 m/s, 0.37 kW geared motor + SINAMICS G120C,
photoelectric counting/inspection/reject confirmation, dual
jam detection (blocked-sensor timers + zero-speed switch).

## Architecture

```mermaid
flowchart TB
  ES[E-stop dual-channel + guard switch] --> SR[Safety relay 3SK1 / F-CPU<br/>PL d Cat 3 concept]
  SR --> STO[VFD STO + contactor]
  PE[PE1-PE4 + zero-speed] --> FB[FB_Conveyor state machine<br/>S7-1214C: IDLE/STARTING/RUNNING/<br/>STOPPING/JAMMED/ESTOP/FAULT]
  SR -. monitor only .-> FB
  FB --> VFD[G120C run + speed] --> M[0.37 kW geared motor]
  FB --> PUSH[Reject pusher] & BCN[Beacon/buzzer] & UP[Upstream enable]
  FB <--> HMI[KTP700 HMI] & MB[Modbus TCP/RTU SCADA]
```

Safety functions are hardwired (safety relay → STO); the standard
PLC program, HMI and Modbus only monitor them. A Modbus start
request during E-stop is refused — tested (TP-18).

## Repository layout

```
docs/        requirements & architecture, I/O list, ladder rung-by-rung,
             SCL notes, HMI spec, safety concept + risk assessment,
             test plan (TP-01..18), results report
plc/         FB_Conveyor.scl — TIA-style SCL function block (design source)
simulator/   conveyor_sim.py — executable state machine + fault injection
modbus/      modbus_sim.py — register map + RTU/TCP frames (CRC verified)
tests/       18 unit tests (state transitions, E-stop, jam, counting, Modbus)
data/        sim_results.json / .csv
```

## Run the simulation (no hardware, no TIA Portal)

```bash
python3 simulator/conveyor_sim.py     # 4 scenarios: production, jam, E-stop, slip/overload
python3 modbus/modbus_sim.py          # live register read + E-stop override attempt
python3 -m unittest discover -s tests -v
```
Requires Python 3.10+, standard library only.

## Key design points (the interview version)

- **Seal-in + permissives + fault latch** in ladder; identical
  behaviour as an SCL `CASE` state machine — both documented, and
  the simulator *is* the state machine.
- **Two diverse jam detections**: blocked-sensor TON (healthy
  product clears in 0.4 s, timer 2.0 s = 5× margin) and
  zero-speed switch for belt slip. Thermal overload is backup
  only — simulation quantifies why (1.75 s vs 43.7 s).
- **Edge-triggered DInt counting**, reject tracking by product
  queue (exact after stop/speed change; ladder TON-delay version
  documented with its limitation), PE4 reject confirmation.
- **Fail-safe conventions**: NC-wired stop/overload/E-stop chain
  programmed as "OK = TRUE", so wire-break = stop.
- **Modbus done properly**: scaled integers, 32-bit counters,
  momentary command bits, range-checked setpoints, and no path
  around the safety chain.

## BOM (training-rig build, approx. DE distributor prices)

| Item | Qty | € approx |
|---|---|---|
| Siemens S7-1214C DC/DC/DC (1214FC safety variant: +~€250) | 1 | 520 |
| KTP700 Basic PN HMI | 1 | 480 |
| SINAMICS G120C 0.37 kW (STO) | 1 | 550 |
| Geared motor 0.37 kW (e.g. SEW) | 1 | 450 |
| Safety relay SIRIUS 3SK1 + E-stop dual-channel + guard switch | 1 set | 300 |
| Photoelectric sensors PE1–PE4 + zero-speed switch | 5 | 300 |
| Pneumatic pusher, valve, air preparation | 1 set | 220 |
| SITOP 24 V PSU, contactor, motor protection, terminals | 1 set | 300 |
| Pushbuttons, stack light, buzzer | 1 set | 150 |
| Panel enclosure, cable, glands, labelling | 1 set | 400 |
| Conveyor frame, belt, drums, guide rails (rig) | 1 | 900 |
| **Total** | | **~4 600** |

Vision system is an interface (`Vision_NOK` input) — camera
excluded. Prices are planning estimates, not quotations.

## Limitations (honest)

- Not compiled in TIA Portal, not wired, not measured. SCL follows
  TIA conventions but needs compile-check + FAT on the real rig.
- Safety design is a PL d / Category 3 *concept* with risk table —
  not SISTEMA-verified, not certified (see docs/safety.md).
- Simulator models product flow, timers and a first-order thermal
  model; sensor bounce, pusher pneumatics, belt stretch and real
  infeed variation are not modelled.
- Ladder reject tracking (TON delay) is speed-sensitive; SCL queue
  is exact, encoder shift-register is the production upgrade.

## Roadmap

TIA Portal project (enter ladder/SCL, compile) → panel build →
FAT with the same TP-01..18 numbers on hardware → SISTEMA safety
verification → encoder-based reject tracking → OPC UA / PROFINET
SCADA variant → multi-line FB reuse demo.

## Companion project

Smart Energy Monitor (ESP32 + INA219 + Modbus + ML) — the Modbus
register discipline and simulation-first method carry across both.
