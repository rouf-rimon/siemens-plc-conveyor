#!/usr/bin/env python3
"""Siemens PLC conveyor automation — state-machine simulator.

Models the control logic documented in docs/ladder-logic.md and
plc/FB_Conveyor.scl as an executable Python state machine, so the
logic can be tested without TIA Portal or hardware.

IMPORTANT (honest labelling): this is a *logic simulator*. It is not
TIA Portal, it does not run on an S7-1200, and no physical conveyor
exists yet. The ladder/SCL in this repo is the design that would be
entered into TIA Portal in the hardware phase; this simulator proves
the state logic, timers, counting and fault handling behave as
specified before that step.

Plant model (design values, see docs/requirements-architecture.md):
  conveyor length 3.0 m, belt speed 0.5 m/s (VFD), product 0.20 m
  long, infeed period 1.2 s, 5 % defective rate (vision/inspection
  input at PE2), reject pusher at 1.8 m, exit counter PE3 at 2.8 m.
  Motor 0.37 kW geared, In = 1.15 A, normal running ~0.8 A
  (sizing calc in docs/requirements-architecture.md).

PLC scan cycle is modelled as a fixed-step scan (default dt = 50 ms
in simulation time; a real S7-1200 program of this size scans in
~5-15 ms — the timers/edges below are scan-rate independent).
"""
from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class State(str, Enum):
    IDLE = "IDLE"
    STARTING = "STARTING"    # VFD ramp-up, permissives re-checked
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"    # controlled (Category 1 style) ramp-down
    JAMMED = "JAMMED"        # latched fault: jam detected
    ESTOP = "ESTOP"          # latched: E-stop pressed, no auto-restart
    FAULT = "FAULT"          # latched fault: overload / guard opened


@dataclass
class Product:
    pid: int
    x: float                      # centre position along belt [m]
    defective: bool = False
    inspected: bool = False       # passed PE2 inspection point
    reject_armed: bool = False    # defective -> diverter will fire
    rejecting: float = 0.0        # pusher stroke timer remaining [s]
    stuck_at: float | None = None # jam injection: wedges at this x
    stuck: bool = False


@dataclass
class Config:
    length_m: float = 3.0
    belt_speed_mps: float = 0.5
    accel_mps2: float = 0.5
    product_len_m: float = 0.20
    min_pitch_m: float = 0.35          # product + minimum gap
    infeed_period_s: float = 1.2
    defect_rate: float = 0.05
    pe1_m: float = 0.2                 # entry counter
    pe2_m: float = 1.5                 # inspection trigger
    diverter_m: float = 1.8            # reject pusher
    pe3_m: float = 2.8                 # exit (good) counter
    jam_blocked_time_s: float = 2.0    # sensor blocked > this = jam
    zero_speed_time_s: float = 1.0     # motor on, belt still = jam
    ramp_time_s: float = 1.0
    pusher_stroke_s: float = 0.4
    motor_in_a: float = 1.15
    motor_run_a: float = 0.8
    motor_jam_a: float = 2.6
    jam_detection_enabled: bool = True  # test-only: prove overload backup


@dataclass
class ConveyorSim:
    """One scan = step(dt). Inputs are set as attributes / pulses."""

    cfg: Config = field(default_factory=Config)
    seed: int = 42

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self.state = State.IDLE
        self.t = 0.0
        self.belt_speed = 0.0            # actual belt speed [m/s]
        self.motor_run = False           # output Q0.0 / VFD run command
        self.diverter_out = False        # output Q0.1 pusher solenoid
        self.beacon = "off"              # off | green | amber | red
        # hardwired inputs (True = healthy for NC safety chain)
        self.estop_ok = True
        self.guard_closed = True
        self.downstream_ready = True
        self.overload_contact_ok = True  # motor protection relay NC contact
        self.infeed_enable = True
        # one-scan pulses
        self._start_pulse = False
        self._stop_pulse = False
        self._reset_pulse = False
        # plant
        self.products: list[Product] = []
        self._next_pid = 1
        self._infeed_timer = 0.0
        self.belt_slip = False           # jam injection: belt not moving
        self._jam_inject_armed = False
        # sensors / edges
        self.pe1 = self.pe2 = self.pe3 = self.pe4 = False
        self._pe_prev = {"pe1": False, "pe3": False}
        self._blocked_timer = {"pe1": 0.0, "pe2": 0.0, "pe3": 0.0}
        self._zero_speed_timer = 0.0
        self._state_timer = 0.0
        # counters / metrics
        self.spawned = 0
        self.in_count = 0
        self.good_count = 0
        self.reject_count = 0
        self.manual_removed = 0
        self.jam_events: list[dict] = []
        self.alarm_code = 0              # see docs/hmi-spec.md alarm list
        self.alarm_text = ""
        self.motor_current_a = 0.0
        self.thermal = 0.0               # I2t thermal image, trip at 1.0
        self.run_time_s = 0.0
        self.down_time_s = 0.0
        self._jam_started_at: float | None = None
        self._reject_confirm_timer = 0.0
        self.reject_fail_alarms = 0
        self._good_timestamps: list[float] = []  # rolling throughput
        self._pe4_hold = 0.0

    # ---------- operator inputs (pushbuttons) ----------
    def press_start(self) -> None:
        self._start_pulse = True

    def press_stop(self) -> None:
        self._stop_pulse = True

    def press_reset(self) -> None:
        self._reset_pulse = True

    def press_estop(self) -> None:
        self.estop_ok = False

    def release_estop(self) -> None:
        self.estop_ok = True

    # ---------- fault injection (test/demo only) ----------
    def inject_jam_blocked_sensor(self) -> None:
        """Next product wedges at PE2 and blocks it (guide-rail jam)."""
        self._jam_inject_armed = True
        for p in self.products:
            if p.x < self.cfg.pe2_m:
                p.stuck_at = self.cfg.pe2_m
                self._jam_inject_armed = False
                break

    def inject_belt_slip(self) -> None:
        self.belt_slip = True

    def clear_jam(self) -> None:
        """Operator removes the wedged product and frees the belt."""
        kept = []
        for p in self.products:
            if p.stuck:
                self.manual_removed += 1
            else:
                kept.append(p)
        self.products = kept
        self.belt_slip = False
        self._jam_inject_armed = False

    # ---------- helpers ----------
    @property
    def permissives_ok(self) -> bool:
        return (self.estop_ok and self.guard_closed
                and self.downstream_ready and self.overload_contact_ok
                and self.thermal < 0.5)

    def _sensor(self, pos: float) -> bool:
        half = self.cfg.product_len_m / 2
        return any(abs(p.x - pos) < half for p in self.products)

    def _set_alarm(self, code: int, text: str) -> None:
        self.alarm_code, self.alarm_text = code, text

    def _enter(self, state: State) -> None:
        self.state = state
        self._state_timer = 0.0

    # ---------- one PLC scan ----------
    def step(self, dt: float = 0.05) -> None:
        cfg = self.cfg
        self.t += dt
        self._state_timer += dt

        # --- safety chain first: E-stop overrides everything, same scan.
        # In the real panel this is hardwired (safety relay -> STO /
        # contactor); the PLC only monitors it. Modelled here as the
        # highest-priority transition. No auto-restart on release.
        if not self.estop_ok and self.state is not State.ESTOP:
            self._enter(State.ESTOP)
            self._set_alarm(100, "E-STOP PRESSED")
        if self.state is State.ESTOP:
            self.motor_run = False
            self.belt_speed = 0.0
            if self.estop_ok and self._reset_pulse:
                self._enter(State.IDLE)
                self._set_alarm(0, "")
            self._end_scan(dt)
            return

        # --- motor protection relay contact (hardwired trip, monitored)
        if not self.overload_contact_ok and self.state not in (
                State.FAULT, State.JAMMED):
            self._enter(State.FAULT)
            self._set_alarm(110, "MOTOR OVERLOAD TRIP")

        # --- state machine (mirrors FB_Conveyor CASE in SCL) ---
        if self.state is State.IDLE:
            self.motor_run = False
            if self._start_pulse and self.permissives_ok:
                self._enter(State.STARTING)
                self._set_alarm(0, "")
            elif self._start_pulse:
                self._set_alarm(120, "START BLOCKED: PERMISSIVE MISSING")

        elif self.state is State.STARTING:
            self.motor_run = True
            if not self.guard_closed:
                self._enter(State.FAULT)
                self._set_alarm(130, "GUARD OPENED")
            elif self._state_timer >= cfg.ramp_time_s:
                self._enter(State.RUNNING)

        elif self.state is State.RUNNING:
            self.motor_run = True
            if not self.guard_closed:
                self._enter(State.FAULT)
                self._set_alarm(130, "GUARD OPENED")
            elif self._stop_pulse or not self.downstream_ready:
                self._enter(State.STOPPING)
                if not self.downstream_ready:
                    self._set_alarm(140, "DOWNSTREAM NOT READY - STOPPED")

        elif self.state is State.STOPPING:
            self.motor_run = False
            if self.belt_speed <= 0.01:
                self._enter(State.IDLE)

        elif self.state in (State.JAMMED, State.FAULT):
            self.motor_run = False
            fault_cleared = (
                not any(p.stuck for p in self.products)
                and not self.belt_slip
                and self.overload_contact_ok
                and self.guard_closed
                and self.thermal < 0.5)
            if self._reset_pulse and fault_cleared:
                self._enter(State.IDLE)
                self._set_alarm(0, "")
                self._blocked_timer = {k: 0.0 for k in self._blocked_timer}
                self._zero_speed_timer = 0.0

        # --- belt physics: ramp toward target, or slip/stuck load ---
        target = cfg.belt_speed_mps if self.motor_run else 0.0
        if self.belt_slip and self.motor_run:
            self.belt_speed = 0.0
        elif self.belt_speed < target:
            self.belt_speed = min(target,
                                  self.belt_speed + cfg.accel_mps2 * dt)
        elif self.belt_speed > target:
            self.belt_speed = max(target,
                                  self.belt_speed - cfg.accel_mps2 * dt)

        self._update_products(dt)
        self._update_sensors_and_counters(dt)
        self._update_jam_detection(dt)
        self._update_motor(dt)

        if self.state is State.RUNNING:
            self.run_time_s += dt
        elif self.state in (State.JAMMED, State.FAULT, State.ESTOP):
            self.down_time_s += dt
        self._end_scan(dt)

    def _end_scan(self, dt: float) -> None:
        self._start_pulse = self._stop_pulse = self._reset_pulse = False
        self.beacon = {
            State.RUNNING: "green", State.STARTING: "green",
            State.STOPPING: "amber", State.IDLE: "amber",
            State.JAMMED: "red", State.FAULT: "red",
            State.ESTOP: "red",
        }[self.state]

    def _update_products(self, dt: float) -> None:
        cfg = self.cfg
        # infeed: spawn only while running, entry zone clear
        self._infeed_timer += dt
        entry_clear = all(p.x > cfg.min_pitch_m for p in self.products)
        if (self.state is State.RUNNING and self.infeed_enable
                and self._infeed_timer >= cfg.infeed_period_s
                and entry_clear):
            self._infeed_timer = 0.0
            p = Product(pid=self._next_pid, x=0.0,
                        defective=self.rng.random() < cfg.defect_rate)
            self._next_pid += 1
            if self._jam_inject_armed:
                p.stuck_at = cfg.pe2_m
                self._jam_inject_armed = False
            self.products.append(p)
            self.spawned += 1

        # move front-to-back so pile-up behind a stuck product works
        ordered = sorted(self.products, key=lambda p: -p.x)
        ahead_x: float | None = None
        for p in ordered:
            if p.rejecting > 0:
                p.rejecting -= dt
                if p.rejecting <= 0:
                    self.reject_count += 1
                    self.pe4 = True     # reject-bin confirm pulse
                    self._reject_confirm_timer = 0.0
                    self.products.remove(p)
                ahead_x = p.x
                continue
            if p.stuck:
                ahead_x = p.x
                continue
            new_x = p.x + self.belt_speed * dt
            if p.stuck_at is not None and new_x >= p.stuck_at:
                new_x = p.stuck_at
                p.stuck = True
                if self._jam_started_at is None:
                    self._jam_started_at = self.t
            if ahead_x is not None:
                new_x = min(new_x, ahead_x - cfg.product_len_m - 0.02)
            p.x = max(p.x, new_x) if not p.stuck else new_x
            ahead_x = p.x

            # inspection at PE2: defective -> arm the diverter
            if not p.inspected and p.x >= cfg.pe2_m:
                p.inspected = True
                if p.defective:
                    p.reject_armed = True
            # diverter fires when an armed product reaches the pusher
            if p.reject_armed and p.x >= cfg.diverter_m:
                p.reject_armed = False
                p.rejecting = cfg.pusher_stroke_s
                self.diverter_out = True
                self._reject_confirm_timer = 1.0  # expect PE4 within 1 s
            if p.x > cfg.length_m:
                self.products.remove(p)

        if not any(p.rejecting > 0 for p in self.products):
            self.diverter_out = False
        # reject-confirm watchdog (warning alarm, line keeps running)
        if self._reject_confirm_timer > 0:
            self._reject_confirm_timer -= dt
            if self._reject_confirm_timer <= 0 and not self.pe4:
                self.reject_fail_alarms += 1
                self._set_alarm(150, "REJECT NOT CONFIRMED (PE4)")

    def _update_sensors_and_counters(self, dt: float) -> None:
        cfg = self.cfg
        self.pe1 = self._sensor(cfg.pe1_m)
        self.pe2 = self._sensor(cfg.pe2_m)
        self.pe3 = self._sensor(cfg.pe3_m)
        # rising-edge counting (R_TRIG in ladder/SCL): one count per
        # product no matter how many scans the sensor stays blocked
        if self.pe1 and not self._pe_prev["pe1"]:
            self.in_count += 1
        if self.pe3 and not self._pe_prev["pe3"]:
            self.good_count += 1
            self._good_timestamps.append(self.t)
        self._pe_prev = {"pe1": self.pe1, "pe3": self.pe3}
        if self.pe4:
            self._pe4_hold += dt
            if self._pe4_hold >= 0.2:   # PE4 confirm pulse held 200 ms
                self.pe4 = False
                self._pe4_hold = 0.0

    def _update_jam_detection(self, dt: float) -> None:
        if not self.cfg.jam_detection_enabled:
            return
        if self.state not in (State.RUNNING, State.STARTING):
            return
        # (a) blocked-sensor timers: a healthy product clears a sensor
        # in product_len/speed = 0.4 s; 2.0 s blocked = jam (5x margin)
        for name, active in (("pe1", self.pe1), ("pe2", self.pe2),
                             ("pe3", self.pe3)):
            self._blocked_timer[name] = (
                self._blocked_timer[name] + dt if active else 0.0)
            if self._blocked_timer[name] >= self.cfg.jam_blocked_time_s:
                self._trip_jam(f"{name.upper()} BLOCKED")
                return
        # (b) zero-speed switch: motor commanded, belt not moving
        if self.motor_run and self.belt_speed < 0.05:
            # ignore ramp-up: only after STARTING completes
            if self.state is State.RUNNING:
                self._zero_speed_timer += dt
                if self._zero_speed_timer >= self.cfg.zero_speed_time_s:
                    self._trip_jam("ZERO-SPEED (BELT SLIP / LOCKED)")
        else:
            self._zero_speed_timer = 0.0

    def _trip_jam(self, cause: str) -> None:
        detect_s = (self.t - self._jam_started_at
                    if self._jam_started_at is not None else None)
        self.jam_events.append({"t": round(self.t, 2), "cause": cause,
                                "detection_time_s": (
                                    round(detect_s, 2)
                                    if detect_s is not None else None)})
        self._jam_started_at = None
        self._enter(State.JAMMED)
        self.motor_run = False
        self._set_alarm(160, f"JAM DETECTED: {cause}")

    def _update_motor(self, dt: float) -> None:
        cfg = self.cfg
        if not self.motor_run:
            self.motor_current_a = 0.0
        elif any(p.stuck for p in self.products):
            self.motor_current_a = cfg.motor_jam_a
        elif self.belt_slip:
            self.motor_current_a = 0.5   # motor turning, belt not driven
        else:
            load = min(len(self.products), 6) * 0.05
            self.motor_current_a = cfg.motor_run_a - 0.2 + load
        # thermal image (I2t), trip at 1.0, cools when below In.
        # Backup protection: jam detection should stop the line long
        # before this trips (see test_overload_is_backup_to_jam...).
        ratio = self.motor_current_a / cfg.motor_in_a
        if ratio > 1.0:
            self.thermal += (ratio ** 2 - 1.0) * dt / 180.0
        else:
            self.thermal = max(0.0, self.thermal - dt / 300.0)
        if self.thermal >= 1.0 and self.state not in (
                State.FAULT, State.ESTOP):
            self._enter(State.FAULT)
            self.motor_run = False
            self._set_alarm(110, "MOTOR OVERLOAD (THERMAL MODEL)")

    # ---------- run helpers / metrics ----------
    def run(self, seconds: float, dt: float = 0.05) -> None:
        for _ in range(int(seconds / dt)):
            self.step(dt)

    @property
    def rolling_throughput_per_min(self) -> float:
        """Good products in the last 60 s (what the HMI trend shows)."""
        cutoff = self.t - 60.0
        self._good_timestamps = [x for x in self._good_timestamps
                                 if x >= cutoff]
        return float(len(self._good_timestamps))

    def metrics(self) -> dict:
        total_out = self.good_count + self.reject_count
        elapsed_min = self.t / 60.0
        run_min = self.run_time_s / 60.0
        return {
            "sim_time_s": round(self.t, 1),
            "state": self.state.value,
            "spawned": self.spawned,
            "in_count": self.in_count,
            "good_count": self.good_count,
            "reject_count": self.reject_count,
            "manual_removed": self.manual_removed,
            "on_belt": len(self.products),
            "reject_rate_pct": (round(100 * self.reject_count / total_out, 2)
                                if total_out else 0.0),
            "good_throughput_per_min_wall": (
                round(self.good_count / elapsed_min, 2) if elapsed_min else 0),
            "good_throughput_per_min_running": (
                round(self.good_count / run_min, 2) if run_min else 0),
            "availability_pct": (
                round(100 * self.run_time_s
                      / max(self.run_time_s + self.down_time_s, 1e-9), 2)),
            "jam_events": self.jam_events,
            "reject_fail_alarms": self.reject_fail_alarms,
            "rolling_throughput_per_min": self.rolling_throughput_per_min,
            "alarm": f"{self.alarm_code} {self.alarm_text}".strip(),
        }


def theoretical_throughput(cfg: Config) -> dict:
    """Belt capacity vs infeed limit vs expected good output."""
    belt_max = cfg.belt_speed_mps / cfg.min_pitch_m * 60
    infeed = 60.0 / cfg.infeed_period_s
    return {
        "belt_capacity_per_min": round(belt_max, 1),
        "infeed_rate_per_min": round(infeed, 1),
        "expected_good_per_min": round(infeed * (1 - cfg.defect_rate), 1),
        "transit_time_s": round(cfg.length_m / cfg.belt_speed_mps, 1),
        "sensor_clear_time_s": round(
            cfg.product_len_m / cfg.belt_speed_mps, 2),
    }


def demo() -> dict:
    """Four scenarios; writes data/sim_results.{json,csv}."""
    results: dict[str, dict] = {}

    # 1) Normal production, 10 min, then flush the belt and count check
    sim = ConveyorSim(seed=42)
    sim.press_start()
    sim.run(600)
    steady = {"good_at_600s": sim.good_count,
              "rolling_throughput_steady_per_min": sim.rolling_throughput_per_min}
    sim.infeed_enable = False
    sim.run(30)                       # flush: everything exits/rejects
    results["normal_10min"] = {**steady, **sim.metrics()}
    results["normal_10min"]["conservation_ok"] = (
        sim.spawned == sim.good_count + sim.reject_count
        + sim.manual_removed + len(sim.products))

    # 2) Jam: product wedges at PE2, blocked-sensor timer trips
    sim = ConveyorSim(seed=7)
    sim.press_start()
    sim.run(30)
    sim.inject_jam_blocked_sensor()
    for _ in range(int(60 / 0.05)):
        sim.step()
        if sim.state is State.JAMMED:
            break
    results["jam_blocked_sensor"] = sim.metrics()
    sim.clear_jam()
    sim.press_reset(); sim.step()
    sim.press_start(); sim.run(5)
    results["jam_blocked_sensor"]["recovered_state"] = sim.state.value

    # 3) E-stop during running, release must NOT auto-restart
    sim = ConveyorSim(seed=7)
    sim.press_start(); sim.run(20)
    sim.press_estop(); sim.step()
    estop_state, motor = sim.state.value, sim.motor_run
    sim.release_estop(); sim.run(3)
    results["estop"] = {"state_on_press": estop_state,
                        "motor_off_same_scan": not motor,
                        "state_after_release_no_reset": sim.state.value}
    sim.press_reset(); sim.step()
    results["estop"]["state_after_reset"] = sim.state.value

    # 4) Belt slip -> zero-speed jam; and overload backup timing
    sim = ConveyorSim(seed=7)
    sim.press_start(); sim.run(20)
    t0 = sim.t
    sim.inject_belt_slip()
    for _ in range(int(30 / 0.05)):
        sim.step()
        if sim.state is State.JAMMED:
            break
    results["belt_slip"] = {"detection_time_s": round(sim.t - t0, 2),
                            **sim.metrics()}

    cfg = Config(jam_detection_enabled=False)
    sim = ConveyorSim(cfg=cfg, seed=7)
    sim.press_start(); sim.run(20)
    sim.inject_jam_blocked_sensor()
    t_jam = None
    for _ in range(int(300 / 0.05)):
        sim.step()
        if t_jam is None and any(p.stuck for p in sim.products):
            t_jam = sim.t
        if sim.state is State.FAULT:
            break
    results["overload_backup_no_jam_detection"] = {
        "thermal_trip_after_jam_s": (round(sim.t - t_jam, 1)
                                     if t_jam else None),
        **sim.metrics()}

    results["theoretical"] = theoretical_throughput(Config())

    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    (out / "sim_results.json").write_text(json.dumps(results, indent=2))
    with open(out / "sim_results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["scenario", "metric", "value"])
        for scen, vals in results.items():
            for k, v in vals.items():
                w.writerow([scen, k, v])
    return results


if __name__ == "__main__":
    for name, vals in demo().items():
        print(f"\n== {name} ==")
        for k, v in vals.items():
            print(f"  {k}: {v}")
