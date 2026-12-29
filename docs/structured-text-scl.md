# Structured Text (SCL) — Design Notes

Source: [`plc/FB_Conveyor.scl`](../plc/FB_Conveyor.scl) — a
function block written to TIA Portal SCL conventions for the
S7-1214C. **Honest status:** it has not been compiled in TIA Portal
yet (hardware phase). Its behaviour is proven by the Python
simulator, which implements the identical state machine and passes
18 tests. Treat the SCL as reviewable design source, exactly as a
controls engineer would circulate before a build.

## Why a function block + state machine

- `FB_Conveyor` encapsulates one conveyor: inputs = field devices,
  outputs = actuators/status, instance DB = counters, timers,
  queue. A second line = a second instance, not copy-pasted code.
- The `CASE #State OF` machine (IDLE → STARTING → RUNNING →
  STOPPING, with JAMMED / ESTOP / FAULT latched) makes illegal
  transitions impossible by construction: there is no code path
  from ESTOP to RUNNING, which is precisely the
  prevention-of-unexpected-restart requirement.
- Ladder seal-in (docs/ladder-logic.md Network 2) and this state
  machine are the same behaviour in two idioms; a real project
  often mixes both.

## Key SCL idioms used (and why)

| Idiom | Where | Why |
|---|---|---|
| `R_TRIG` instances in VAR | PE1/PE2/PE3/PE4 counting | One count per product regardless of scan rate; instance must be static (VAR), never a temp |
| `TON` / `TP` instances | Jam timers, ramp, pusher stroke, reject watchdog | IEC timers are function blocks — call every scan with `IN`/`PT`, read `.Q` |
| Enum-as-Int + named constants | State | S7-1200 SCL has no true enum type in classic style; constants keep CASE readable |
| Queue `Array[1..16] of Bool` | Reject tracking | Defect verdict travels with the product; correct after stop/restart and speed changes, unlike a TON delay |
| Fail-safe booleans (`EStop_OK`, `Overload_OK`) | Permissives | TRUE = healthy, so wire-break / power-loss reads as fault |
| Alarm code as Int | HMI + Modbus | One source of truth; HMI alarm view and Modbus register 1 read the same value |

## Scan-cycle thinking

The block is called once per OB1 scan (~5–15 ms for this program
size on an S7-1214C). Everything is level/edge based, no loops
waiting on time, no blocking — the cardinal rule of PLC
programming: **the program must never wait; timers remember.**
The Python simulator uses a 50 ms step and the logic is
scan-rate independent by design (edges + timers, not scan counts).

## TIA Portal entry checklist (hardware phase)

1. Create project, add S7-1214C DC/DC/DC, set PROFINET name/IP.
2. PLC tags from docs/io-list.md; import `FB_Conveyor.scl` as an
   external source and generate the block.
3. Instance DB: set InCount/GoodCount/RejectCount retentive.
4. OB1: call FB with I/O tags; add `MB_SERVER` for Modbus TCP
   (holding-register DB mirrors io-list.md map) or CM 1241 +
   `MB_COMM_LOAD`/`MB_SLAVE` for RTU.
5. G120C: commission via Startdrive, STO wired to safety relay,
   run/speed via terminals or PROFINET telegram.
6. KTP700: screens per docs/hmi-spec.md, alarm classes wired to
   AlarmCode.
7. Compile, download, then run the FAT version of
   docs/test-plan.md on the real rig — same TP numbers, physical
   checks (sensor alignment, pusher timing, E-stop STO proof).
