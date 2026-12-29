# HMI Specification — KTP700 Basic PN (WinCC Comfort design)

Design spec for the operator panel; screens are **not yet built in
TIA Portal** (hardware phase). Alarm codes and values below match
the simulator, SCL and Modbus map exactly — one source of truth.

## Design principles

- Operator sees line state in < 2 seconds from across the hall:
  big state banner + stack-light colours mirrored on screen.
- Every alarm says **what happened + what to do**, not just a code.
- Start/stop/reset on HMI are *requests* through the same
  permissives as the pushbuttons; E-stop is never an HMI function.
- Settings that can break the process (jam timer, speed, counter
  reset) sit behind user levels.

## Screens

### 1. Overview (home)
Line mimic (infeed → PE1 → inspection → pusher → PE3 → downstream,
reject bin below) with live sensor lamps PE1–PE4, belt animation
while running, state banner (IDLE/RUNNING/JAMMED/E-STOP…),
counters In / Good / Reject, rolling throughput (products/min),
reject rate %, belt speed, motor current, Start / Stop / Reset
buttons (enabled only when the action is legal in current state),
active alarm banner.

### 2. Alarms
WinCC alarm view: active + history (buffered), timestamp,
acknowledge button, alarm class colour. Fault-class alarms
require acknowledgement before reset is accepted.

### 3. Trends
Trend view + data log (CSV on USB/SD): throughput, motor current,
reject rate, 1 s logging while running. Purpose: spot drift
(rising current = belt/mechanical problem; rising reject rate =
upstream process problem) before it becomes downtime.

### 4. I/O diagnostics
Live table of every DI/DO from io-list.md with tag names — the
first screen a maintenance tech opens. Forcing is **not** offered
on the HMI (force table in TIA only, engineer level, because a
forced sensor defeats jam detection).

### 5. Settings (password: Operator / Engineer)
| Setting | Range | Level |
|---|---|---|
| Belt speed setpoint | 0.1–1.0 m/s | Operator |
| Jam blocked-sensor time | 0.5–10.0 s | Engineer |
| Shift counter reset | — | Operator (logged) |
| Reject-not-confirmed action | Warn only / stop line | Engineer |

### 6. Production / shift report
Shift totals, run time, downtime by cause (jam / fault / E-stop /
downstream), availability %, good vs reject, export to CSV.
Downtime-by-cause is what turns this from a demo into something a
production manager asks for.

## Alarm list (matches simulator / SCL / Modbus register 1)

| Code | Text (what + action) | Class | Line behaviour |
|---|---|---|---|
| 100 | E-STOP PRESSED — check area, release E-stop, press Reset, then Start | Safety | Stopped (hardwired STO), latched |
| 110 | MOTOR OVERLOAD — check for jam/mechanical blockage, let motor cool, Reset | Fault | Stopped, latched |
| 120 | START BLOCKED — a permissive is missing (see diagnostics) | Warning | Start refused |
| 130 | GUARD OPENED — close guard, Reset, Start | Fault | Stopped, latched |
| 140 | DOWNSTREAM NOT READY — line stopped, will need Start when ready | Warning | Controlled stop |
| 150 | REJECT NOT CONFIRMED — check reject bin/pusher/air pressure | Warning | Keeps running (configurable) |
| 160 | JAM DETECTED — clear product at highlighted sensor, Reset, Start | Fault | Stopped, latched, upstream disabled |

Alarm classes: **Safety** (red, buzzer, ack + reset sequence),
**Fault** (red, buzzer until ack, latched), **Warning** (amber,
no buzzer, auto-clear when cause clears), **Info** (event log
only: start, stop, shift reset, setpoint change with user name).

## User administration

| Level | Can do |
|---|---|
| Operator (no login for view/start/stop) | Run line, ack alarms, shift reset |
| Engineer (password) | Settings, jam timer, diagnostics |
| Admin | User management, recipe/download functions |

Default passwords are changed at commissioning and recorded in the
machine file — never left as Siemens defaults (a real audit point
under IEC 62443 thinking, worth mentioning in interviews).
