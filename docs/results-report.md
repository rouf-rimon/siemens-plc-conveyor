# Results Report — Simulation (all numbers simulated)

Reproduce: `python3 simulator/conveyor_sim.py` and
`python3 modbus/modbus_sim.py`; raw output in `data/sim_results.json`
/ `.csv`. No physical conveyor exists yet — these numbers validate
the *control logic design*, not hardware performance.

## Throughput

| Metric | Value | Comment |
|---|---|---|
| Belt capacity (0.5 m/s ÷ 0.35 m pitch) | 85.7 products/min | Mechanical ceiling |
| Infeed rate (design) | 50.0 /min | The actual bottleneck — by design |
| Expected good output (5 % defects) | 47.5 /min | Theory |
| Simulated steady-state rolling throughput | **48.0 /min** | Last-60 s window at t = 600 s; sample reject rate in that window ran slightly under 5 % |
| 10 min run totals | 500 in, 479 good, 21 rejected | Reject rate 4.2 % sampled vs 5 % nominal (binomial variation, n = 500) |
| Counting conservation | Exact | 500 = 479 + 21 after flush; in-count = spawned (TP-13) |
| Transit time entry → exit | 6.0 s | 3.0 m at 0.5 m/s |

The line is infeed-limited, not belt-limited: 42 % belt-capacity
headroom means speed could drop to ~0.3 m/s (quieter, gentler) or
infeed could rise to ~80/min before the belt becomes the
constraint. That headroom analysis is the kind of number a
production engineer actually asks for.

## Fault detection timing

| Scenario | Detection / stop time | Mechanism |
|---|---|---|
| Product wedged at PE2 | **1.75 s** wedge-to-stop (2.0 s blocked-sensor timer; sensor blocks ~0.25 s before the wedge point) | TON on PE2 while running |
| Belt slip / locked drum | **1.0 s** | Zero-speed switch timer |
| E-stop pressed | **Same scan** (≤ 50 ms sim step; hardwired STO in hardware) | Safety chain + latched state |
| Jam with jam detection disabled (test only) | **43.7 s** to thermal overload trip | I²t model at 2.6 A jam current vs 1.15 A In |
| False jams in normal running | 0 in 5 min / 10 min runs | 5× timer margin over 0.4 s healthy sensor-clear time |

The 1.75 s vs 43.7 s contrast is the protection-coordination
story of this project: process-level detection (blocked sensor)
stops the line ~25× faster than the thermal device, which remains
as independent backup. Both layers are tested (TP-07, TP-12).

## Recovery behaviour (tested, not assumed)

- E-stop release alone: nothing happens. Start alone: nothing.
  Reset → IDLE, fresh Start → RUNNING (TP-06).
- Jam reset refused while product still wedged; clear + reset +
  start recovers to RUNNING (TP-10).
- Modbus start request during E-stop: refused, state stays ESTOP
  (TP-18). Network commands can never override the safety chain.
- Reject confirmation: 0 missed-confirm alarms across all runs;
  100 %-defect run rejects every product with 0 good escapes
  (TP-15).

## Modbus verification

RTU frame exchange against live sim state after 2 min production:
status word `0x0031` (running + guard OK + downstream ready),
in 99 / good 88 / reject 7, throughput 48.0/min, belt 500 mm/s,
motor 0.85 A, reject rate 7.37 % (early-run sample). CRC-16/Modbus
checked against the known vector `01 03 00 00 00 0A → 0xCDC5`;
corrupted frames get silence per spec (TP-17).

## Limitations of these results

- Product flow is modelled (fixed infeed period, 5 % random
  defects, seed 42) — real infeed variation, sensor bounce,
  pneumatic pusher variation and belt stretch are not modelled.
- Motor current/thermal behaviour is a first-order I²t model, not
  a VFD thermal model or measured data.
- Sim step 50 ms vs real scan 5–15 ms: logic is edge/timer based
  and scan-rate independent, but sub-50 ms timing claims are not
  made.
- Availability/OEE numbers from short fault scenarios are not
  reported as headline metrics — they would be meaningless without
  real MTBF/MTTR data.
