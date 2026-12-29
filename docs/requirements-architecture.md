# Requirements & Architecture — Siemens PLC Conveyor Automation

> **Status: simulation + hardware-ready design.** The control logic is
> fully documented (ladder rung-by-rung + SCL), implemented as a
> Python state-machine simulator, and covered by 18 passing tests.
> It has **not** been entered into TIA Portal or run on a physical
> S7-1200 / conveyor yet — that is the hardware phase (see README
> roadmap). No hardware performance claims are made.

## 1. The line being automated

A 3.0 m inspection/reject conveyor of the kind found between a
filling/packing machine and a case packer:

```
 infeed        PE1      PE2 + vision     pusher      PE3     downstream
  ───►  ┌──────────────────────────────────────────────────────┐  ───►
        │  entry    inspection       reject      exit count    │
        │  count    trigger          diverter    (good only)   │
        └──────────────────────────────────────────────────────┘
                              │ defective
                              ▼  reject bin (PE4 confirm)
```

| Parameter | Design value |
|---|---|
| Conveyor length / belt speed | 3.0 m / 0.5 m/s (VFD, 0.1–1.0 m/s setpoint range) |
| Product | 0.20 m long, ≤ 5 kg, min pitch 0.35 m |
| Infeed rate | 50 products/min (1.2 s period) |
| Defect rate (design assumption) | 5 % flagged by vision/inspection input |
| Transit time, entry → exit | 6.0 s |
| Drive | 0.37 kW geared motor + SINAMICS G120C VFD (STO) |
| Controller | Siemens S7-1214C (1214FC safety variant in safety design) |
| HMI | KTP700 Basic PN |
| SCADA/MES link | Modbus TCP (MB_SERVER) / RTU via CM 1241 |

## 2. Functional requirements

| ID | Requirement |
|---|---|
| FR-01 | Start/stop from pushbuttons and HMI with seal-in (latching) run command; stop is a controlled ramp-down. |
| FR-02 | Start only when all permissives healthy: E-stop chain OK, guard closed, downstream ready, motor protection OK, no latched fault. |
| FR-03 | E-stop stops the drive immediately (hardwired safety chain, PLC monitors); **no automatic restart** on E-stop release or power return — reset, then a fresh start, are both required (IEC 60204-1). |
| FR-04 | Count every product in (PE1), every good product out (PE3), every reject (PE4 confirm); counters survive HMI/Modbus reads and are edge-triggered (no double count). |
| FR-05 | Defective products flagged at inspection (PE2) are diverted by the pusher; a missing reject confirmation raises a warning alarm. |
| FR-06 | Jam detection by two independent methods: (a) any photoelectric sensor blocked > 2.0 s while running, (b) zero-speed switch — motor commanded but belt not moving for > 1.0 s. Jam latches, stops the line, needs operator clear + reset. |
| FR-07 | Motor overload protection (protection relay / VFD thermal model) as independent backup if jam detection fails. |
| FR-08 | Guard opening while running stops the line and latches a fault. Downstream-not-ready causes a controlled stop. |
| FR-09 | HMI: line mimic, state, counts, rolling throughput, reject rate, alarms with acknowledgement, trends, I/O diagnostics, password-protected settings. |
| FR-10 | Modbus register map for SCADA: status, counts (32-bit), throughput, current, alarm code; start/stop/reset *requests* that can never override the hardwired safety chain. |

## 3. Architecture

```mermaid
flowchart TB
  subgraph Safety["Hardwired safety chain (not PLC software)"]
    ES[E-stop dual-channel NC] --> SR[Safety relay 3SK1<br/>or F-CPU 1214FC]
    GD[Guard switch] --> SR
    SR --> STO[VFD STO + contactor]
  end
  subgraph Control["S7-1214C standard program"]
    FB[FB_Conveyor<br/>state machine, timers,<br/>counting, reject tracking]
  end
  PE[PE1-PE4 photoelectric<br/>+ zero-speed switch] --> FB
  PB[Start / Stop / Reset] --> FB
  VIS[Vision OK/NOK] --> FB
  SR -. status feedback .-> FB
  FB --> VFD[G120C VFD run + speed]
  FB --> PUSH[Reject pusher solenoid]
  FB --> BCN[Beacon + buzzer]
  FB <--> HMI[KTP700 HMI<br/>PROFINET]
  FB <--> MB[Modbus TCP/RTU<br/>SCADA / MES]
  VFD --> M[0.37 kW geared motor]
```

Key architectural decision: **safety functions live in hardware**
(safety relay / F-CPU + STO), the standard PLC program only
*monitors* them for display and sequencing. This mirrors real
machine design and is the single most important thing to be able to
explain in an interview. See [safety.md](safety.md).

## 4. Drive sizing (sanity calc)

Worst-case moving mass: 10 products × 5 kg + belt/rollers ≈ 58 kg.
Friction force F = μ·m·g = 0.35 × 58 × 9.81 ≈ 199 N.
Mechanical power P = F·v = 199 × 0.5 ≈ 100 W; with gearbox
η ≈ 0.7 and a service factor of ~2 for starting/jam torque and
future heavier products → **0.37 kW geared motor** (In ≈ 1.15 A at
400 V) is a defensible standard-frame choice; 0.75 kW would be
oversized for this duty. Drum torque at r = 50 mm: T = F·r ≈ 10 N·m
— the gearbox output rating, not motor kW, is the binding spec.
A VFD (rather than DOL + contactor) is chosen for ramp control
(product stability), speed setpoint from HMI/Modbus, current
readback, and STO for the safety function.

## 5. Design decisions & trade-offs

| Decision | Alternatives | Why this one |
|---|---|---|
| Blocked-sensor + zero-speed jam detection | Motor current only; transit-time tracking | Current-only is slow (thermal backup trips in ~44 s in sim vs 1.75 s for blocked-sensor — see results). Two diverse methods catch both "product wedged, belt slipping under it" and "belt not moving at all". |
| Jam timer 2.0 s | Shorter = faster stop | Healthy product clears a sensor in 0.20/0.5 = 0.4 s. 2.0 s is a 5× margin against false trips from product spacing/speed changes, still stops the line before pile-up damage. Timer scales with speed setpoint in the SCL (t = max(1.0, 5·L/v)). |
| Reject tracking: product queue in SCL, delay timer in ladder | Encoder shift-register | Queue is exact at any speed and is what the simulator implements. Ladder-only version uses a TON delay (0.3 m ÷ 0.5 m/s = 0.6 s) — simpler, but wrong if speed changes mid-transit; documented as its limitation. Production upgrade: encoder-based shift register. |
| Diffuse photoelectric sensors (PE1–PE4) | Through-beam; inductive | Products are opaque cartons; diffuse with background suppression is one-sided wiring and cheap. Through-beam would be the choice for transparent/glossy product. |
| Modbus TCP + RTU map | PROFINET to SCADA; OPC UA | Modbus is the lowest-common-denominator MES link and demonstrates register-map design; S7-1200 supports OPC UA only on higher firmware/CPU variants — noted as roadmap. |
| State machine (CASE) in SCL, seal-in + fault latch in ladder | Pure ladder everywhere | Same behaviour, two idioms: ladder is what maintenance electricians read on the floor; SCL state machine is what scales. Both are documented and the simulator follows the SCL. |

## 6. What is simulated vs designed vs not yet done

- **Simulated & tested:** state machine, seal-in/permissives,
  E-stop latching, jam detection (both methods), overload backup
  timing, counting/reject conservation, throughput, Modbus frames
  (CRC, function codes, safety rule).
- **Designed, not yet built:** TIA Portal project (ladder + SCL in
  this repo are the source to enter), panel wiring, HMI screens
  (spec in [hmi-spec.md](hmi-spec.md)), safety circuit
  ([safety.md](safety.md)).
- **Not claimed:** any physical measurement, PL certification,
  TIA Portal compilation. SCL is written to TIA conventions but
  must be compile-checked in the hardware phase.
