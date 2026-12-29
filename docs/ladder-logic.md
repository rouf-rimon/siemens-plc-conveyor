# Ladder Logic — Rung by Rung (TIA Portal design)

This is the ladder (LAD) design to enter in TIA Portal, network by
network. It is a **documented design, not a compiled TIA project**
— no TIA Portal claim is made. The identical behaviour is
implemented and tested in `simulator/conveyor_sim.py`, and written
as a state machine in [structured-text-scl.md](structured-text-scl.md)
/ `plc/FB_Conveyor.scl`. Tags per [io-list.md](io-list.md).

Notation: `-| |-` NO contact, `-|/|-` NC contact, `-( )-` coil,
`-(S)-`/`-(R)-` set/reset coil, `[TON]` on-delay timer,
`[R_TRIG]` rising-edge, `[CTU]` count-up.

---

## Network 1 — Permissives (all must be healthy to run)

```
 EStop_OK    Guard_Closed  Overload_OK  Downstream_Rdy  FaultLatch
--| |-----------| |-----------| |-----------| |-------------|/|----( Permissives_OK )
  I0.3          I0.4          I1.3          I1.4
```

Every NC-wired field device (stop, overload, E-stop chain) is
programmed as an NO contact reading "OK = TRUE", so a broken wire
reads FALSE and blocks starting — the fail-safe convention.

## Network 2 — Start/stop seal-in (the classic motor latch)

```
 Start_PB    Stop_PB_OK   Permissives_OK
--| |---+------| |-----------| |--------------( M_RunLatch )
        |  I0.1
 M_RunLatch |
--| |---+
```

Pressing Start energises `M_RunLatch`; its own contact seals it in
when the button is released. Stop (NC wired, opens on press or
wire break) or loss of any permissive breaks the seal. This single
rung is the heart of every motor starter ever built — be able to
draw it from memory.

## Network 3 — Fault latch (jam / guard / overload set it, reset clears)

```
 Jam_Detected --| |---+
 GuardFault   --| |---+---(S M_FaultLatch)
 OverloadTrip --| |---+
 EStop_Pressed--| |---+

 Reset_PB   Cause_Cleared
--| |---------| |------------(R M_FaultLatch)
```

Set/reset (latching) coil: a momentary fault condition is
remembered until an operator resets it **and** the cause is gone.
Reset while still jammed does nothing (test TP-10).

## Network 4 — E-stop monitoring (safety is hardwired, PLC only watches)

```
 EStop_OK
--|/|------------------------(S M_FaultLatch)  + AlarmCode := 100
```

The E-stop button does **not** stop the motor through this rung —
the dual-channel safety relay removes VFD STO/contactor power in
hardware (safety.md). This rung only records the event for the HMI
and blocks restart sequencing. Releasing the E-stop must not
restart anything: Network 2's seal was broken, and the fault latch
needs Reset, then a fresh Start (test TP-05/TP-06, IEC 60204-1
prevention of unexpected restart).

## Network 5 — Drive run command + ramp

```
 M_RunLatch   EStop_OK
--| |-----------| |-----------( VFD_Run Q0.0 )
 M_RunLatch
--| |------------------------( Upstream_Enable Q0.6 )
```

Speed reference and accel/decel ramps live in the G120C
parameters (0.5 m/s nominal, 1 s ramp); the PLC issues run/stop
and the speed setpoint. Controlled stop = remove run, drive ramps
down (stop category 1 behaviour); E-stop = STO (category 0/1 per
safety design).

## Network 6 — In-count (PE1) and good-count (PE3), edge-triggered

```
 PE1_Entry                InCount
--| |----[R_TRIG]--------[CTU CU]   CV = DB.InCount (DInt)
 PE3_Exit                 GoodCount
--| |----[R_TRIG]--------[CTU CU]   CV = DB.GoodCount
```

`R_TRIG` converts "sensor blocked for many scans" into exactly one
count per product (test TP-14). Without edge detection the counter
would increment every scan (~10 ms) while a product passes.
Counters are DInt and retentive; shift reset is an HMI function
with password, not a rung anyone can trip.

## Network 7 — Inspection trigger and reject decision

```
 PE2_Inspect
--| |----[R_TRIG]---+--( Vision_Trigger Q0.7 )
                    |
                    +--[TON T#600ms]-- Vision_NOK --| |---( Reject_Pending )
```

PE2 rising edge triggers the vision system. In the ladder-only
version the reject is timed: pusher is 0.3 m past PE2, at 0.5 m/s
the defective product arrives after 0.6 s, so a TON delays the
NOK flag onto the pusher. **Limitation (say it before the
interviewer does):** if belt speed changes or the line stops
mid-transit, a time-based delay fires at the wrong product. The
SCL version tracks a product queue instead, and the production
upgrade is an encoder shift-register. Knowing *why* the simple
version is fragile is the point of documenting both.

## Network 8 — Diverter pusher pulse + reject confirmation

```
 Reject_Pending  M_RunLatch
--| |--------------| |----[TP T#400ms]----( Diverter_Pusher Q0.1 )

 Diverter_Pusher                    PE4_RejectBin
--| |----[TON T#1s]---+-- PE4 --|/|----( Alarm 150 RejectNotConfirmed )
                      +-- PE4 --| |----[R_TRIG]--[CTU RejectCount]
```

`TP` gives a fixed 0.4 s pusher stroke regardless of input length.
PE4 must confirm the product landed in the reject bin within 1 s;
if not, warning alarm 150 (line keeps running — a missed reject
is a quality event, not a safety event; whether it should stop
the line is a process decision, documented in hmi-spec.md).

## Network 9 — Jam detection A: blocked-sensor timers

```
 PE1_Entry   M_RunLatch
--| |----------| |----[TON T#2s]----+
 PE2_Inspect M_RunLatch             +--( Jam_Detected )
--| |----------| |----[TON T#2s]----+
 PE3_Exit    M_RunLatch             |
--| |----------| |----[TON T#2s]----+
```

A healthy product blocks a sensor for L/v = 0.20/0.5 = 0.4 s.
Blocked for 2.0 s (5× margin) while running = product wedged.
Timer preset is an HMI/Modbus parameter and scales with speed
setpoint in the SCL version. On jam: fault latch sets, run latch
drops, upstream enable drops so the infeed stops feeding the pile.

## Network 10 — Jam detection B: zero-speed switch

```
 M_RunLatch   ZeroSpeed_OK   RampDone
--| |-----------|/|------------| |----[TON T#1s]----( Jam_Detected )
```

Motor commanded, ramp finished, but the tail-drum motion switch
sees no belt movement for 1.0 s = belt slip, broken belt, or
locked drum. This catches the failure mode Network 9 cannot:
everything stopped, so no sensor is "blocked too long" — products
simply never arrive. Diverse redundancy, cheap sensor.

## Network 11 — Overload (backup protection)

```
 Overload_OK
--|/|------------------------(S M_FaultLatch) + AlarmCode := 110
```

The motor protection relay / VFD thermal model trips independently
of PLC logic. Simulation shows why it is only the backup: jam
detection stops the line in 1.75 s; thermal trip alone takes
~44 s, during which the belt grinds against the wedged product
(test TP-12). Protection coordination = fast process detection
first, thermal device as last resort.

## Network 12 — Beacon, buzzer, alarm word

```
 M_RunLatch -------------------------( Beacon_Green  Q0.2 )
 FaultLatch -------------------------( Beacon_Red    Q0.4 )
 NOT Run AND NOT Fault --------------( Beacon_Amber  Q0.3 )
 FaultLatch AND NOT Acknowledged ----( Buzzer        Q0.5 )
```

Plus a MOVE network writing `AlarmCode` (100 E-stop, 110 overload,
120 start blocked, 130 guard, 140 downstream, 150 reject not
confirmed, 160 jam) for HMI alarm view and Modbus register 1.

---

## Ladder vs SCL — same machine, two idioms

| Aspect | Ladder (this doc) | SCL state machine |
|---|---|---|
| Run control | Seal-in latch (N2) | IDLE→STARTING→RUNNING states |
| Fault memory | Set/reset latch (N3) | JAMMED/FAULT/ESTOP states |
| Reject tracking | TON delay (speed-sensitive) | Product queue (exact) |
| Who reads it | Maintenance electricians, 3 a.m. fault-finding | Controls engineers, scaling to multi-line |
| Test evidence | Simulator mirrors the logic | Simulator *is* this state machine |

In a real TIA project both can coexist: safety/status in ladder,
sequencing in SCL — which is exactly how many German machine
builders structure S7-1200 programs.
