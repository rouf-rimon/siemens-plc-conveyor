# I/O List & Tag Table — S7-1214C

CPU: **S7-1214C DC/DC/DC** (14 DI / 10 DO / 2 AI onboard) for the
standard program; safety variant **1214FC** if the F-CPU route in
[safety.md](safety.md) is chosen. Addresses below are the design
assignment to enter in TIA Portal (PLC tags table).

## Digital inputs (24 V DC, PNP sensors)

| Address | Tag | Device | Notes |
|---|---|---|---|
| I0.0 | `Start_PB` | Start pushbutton, NO | Momentary; seal-in in logic |
| I0.1 | `Stop_PB_OK` | Stop pushbutton, **NC wired** | Programmed as NO contact: wire break = stop (fail-safe convention) |
| I0.2 | `Reset_PB` | Reset/acknowledge pushbutton, NO | Clears latched fault only when cause cleared |
| I0.3 | `EStop_OK` | Safety relay feedback contact | Monitor only — E-stop itself is hardwired, see safety.md |
| I0.4 | `Guard_Closed` | Guard door switch (safety-rated, monitored) | Opening while running = fault 130 |
| I0.5 | `PE1_Entry` | Photoelectric, diffuse, at 0.2 m | In-count, rising edge |
| I0.6 | `PE2_Inspect` | Photoelectric at 1.5 m | Inspection trigger; jam blocked-timer |
| I0.7 | `PE3_Exit` | Photoelectric at 2.8 m | Good-count, rising edge |
| I1.0 | `PE4_RejectBin` | Photoelectric in reject chute | Reject confirmation within 1 s of pusher |
| I1.1 | `Vision_NOK` | Vision/inspection system result | TRUE = defective; sampled at PE2 trigger |
| I1.2 | `ZeroSpeed_OK` | Zero-speed / belt-motion switch on tail drum | Pulses while belt moves; loss while running = jam |
| I1.3 | `Overload_OK` | Motor protection relay, **NC contact** | Wire break = trip (fail-safe) |
| I1.4 | `Downstream_Ready` | Downstream machine ready signal | Permissive + controlled stop on loss |
| I1.5 | `Auto_Mode` | Auto/Manual selector switch | Manual = jog/inch for maintenance (guard rules still apply) |

Spare: none onboard — a real panel would add an SM 1221 DI module
for spares/future sensors; noted in BOM options.

## Digital outputs (24 V DC, relay/transistor per load)

| Address | Tag | Device | Notes |
|---|---|---|---|
| Q0.0 | `VFD_Run` | G120C digital input (run command) | Speed ref via analogue/comms; STO is separate hardwired safety input |
| Q0.1 | `Diverter_Pusher` | Pneumatic pusher solenoid valve | 0.4 s stroke pulse; air preparation + pressure switch in panel design |
| Q0.2 | `Beacon_Green` | Stack light green | Running |
| Q0.3 | `Beacon_Amber` | Stack light amber | Idle/stopping (ready, not running) |
| Q0.4 | `Beacon_Red` | Stack light red | Jam/fault/E-stop (flashing = unacknowledged) |
| Q0.5 | `Buzzer` | Panel buzzer | New fault until acknowledged |
| Q0.6 | `Upstream_Enable` | Enable signal to infeed machine | Drops on jam/fault so upstream stops feeding |
| Q0.7 | `Vision_Trigger` | Trigger output to vision system | Fired on PE2 rising edge |

Spare DO: Q1.0, Q1.1.

## Analogue / comms

| Channel | Tag | Signal | Notes |
|---|---|---|---|
| VFD via Modbus RTU / PROFINET | `Motor_Current` | A, scaled | Preferred: read from G120C — no extra transducer. Onboard AI (0–10 V) is **not** used for current; a 4–20 mA transducer would need an SM 1231 AI module (common S7-1200 trap: onboard AI is voltage-only). |
| VFD comms / AO | `Speed_Ref` | 0.1–1.0 m/s setpoint | HMI/Modbus setpoint, ramp in drive |
| PROFINET (X1 P1) | HMI | KTP700 Basic PN | TIA HMI connection, alarm classes in hmi-spec.md |
| Modbus TCP (MB_SERVER) / CM 1241 RS-485 | SCADA | Register map below | Requests only; safety chain cannot be overridden |

## Internal tags / data blocks

| Tag | Type | Purpose |
|---|---|---|
| `DB_Conveyor.State` | Int (enum) | 0 IDLE, 1 STARTING, 2 RUNNING, 3 STOPPING, 4 JAMMED, 5 ESTOP, 6 FAULT |
| `DB_Conveyor.InCount / GoodCount / RejectCount` | DInt | Production counters (retentive) |
| `DB_Conveyor.AlarmCode` | Int | Active alarm, see hmi-spec.md |
| `DB_Conveyor.Throughput` | Real | Rolling 60 s good products/min |
| `DB_Conveyor.RejectQueue` | Array[1..16] of Bool | Defective flags between PE2 and pusher (SCL version) |
| `M_RunLatch`, `M_FaultLatch` | Bool | Ladder-version seal-in / fault latch |

## Modbus register map (implemented in `modbus/modbus_sim.py`)

0-based protocol addresses; classic notation = +40001 (holding),
+30001 (input), +1 (coils), +10001 (discrete inputs).

**Holding registers (FC03/06/16)** — commands & setpoints

| Addr | Name | Scaling / bits |
|---|---|---|
| 0 | Command word | bit0 start req, bit1 stop req, bit2 reset req (momentary, auto-clear) |
| 1 | Belt speed setpoint | mm/s, valid 100–1000, out-of-range ignored |
| 2 | Jam blocked-sensor time | 0.1 s units, valid 0.5–10.0 s |

**Input registers (FC04, read-only)** — status & production

| Addr | Name | Scaling |
|---|---|---|
| 0 | Status word | bit0 running, 1 jammed, 2 E-stop, 3 fault, 4 guard OK, 5 downstream ready, 6 diverter active |
| 1 | Alarm code | see hmi-spec.md |
| 2–3 | In count | 32-bit, high word first |
| 4–5 | Good count | 32-bit |
| 6–7 | Reject count | 32-bit |
| 8 | Throughput | good/min ×10 (rolling 60 s) |
| 9 | Belt speed | mm/s |
| 10 | Motor current | A ×100 |
| 11 | Reject rate | % ×100 |

**Coils (FC01/05):** 0 start req, 1 stop req, 2 reset req.
**Discrete inputs (FC02):** 0–3 PE1–PE4, 4 E-stop OK, 5 guard
closed, 6 overload OK.

Design rules: scaled integers (no floats — word-order ambiguity),
32-bit counters (16-bit wraps at 65 535 ≈ 22 h at full rate),
momentary command bits (a stuck Modbus write cannot hold the line
in start), and **no register can bypass the safety chain**.
