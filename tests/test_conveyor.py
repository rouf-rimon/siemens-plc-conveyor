#!/usr/bin/env python3
"""Unit tests for the conveyor state machine + Modbus layer.

Run: python3 -m unittest discover -s tests -v
These tests are the executable version of docs/test-plan.md
(TP-01..TP-18); each test name carries its test-plan ID.
"""
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulator"))
sys.path.insert(0, str(ROOT / "modbus"))

from conveyor_sim import Config, ConveyorSim, State, theoretical_throughput  # noqa: E402
from modbus_sim import ConveyorModbus, crc16_modbus, rtu_frame  # noqa: E402


def running_sim(seconds=20, seed=7, **cfg_kw):
    sim = ConveyorSim(cfg=Config(**cfg_kw), seed=seed)
    sim.press_start()
    sim.run(seconds)
    assert sim.state is State.RUNNING
    return sim


class TestStartStopSealIn(unittest.TestCase):
    def test_tp01_start_seal_in_and_stop(self):
        sim = ConveyorSim()
        sim.press_start(); sim.step()
        self.assertIs(sim.state, State.STARTING)
        sim.run(2)  # start button long released: seal-in holds
        self.assertIs(sim.state, State.RUNNING)
        self.assertTrue(sim.motor_run)
        sim.press_stop(); sim.run(3)
        self.assertIs(sim.state, State.IDLE)
        self.assertFalse(sim.motor_run)

    def test_tp02_start_blocked_without_permissives(self):
        for attr in ("guard_closed", "downstream_ready",
                     "overload_contact_ok", "estop_ok"):
            sim = ConveyorSim()
            setattr(sim, attr, False)
            sim.press_start(); sim.step()
            self.assertIsNot(sim.state, State.RUNNING, attr)
            self.assertFalse(sim.motor_run, attr)

    def test_tp03_guard_open_while_running_trips_fault(self):
        sim = running_sim()
        sim.guard_closed = False
        sim.step()
        self.assertIs(sim.state, State.FAULT)
        self.assertEqual(sim.alarm_code, 130)

    def test_tp04_downstream_loss_controlled_stop(self):
        sim = running_sim()
        sim.downstream_ready = False
        sim.run(3)
        self.assertIs(sim.state, State.IDLE)
        self.assertEqual(sim.alarm_code, 140)


class TestEStop(unittest.TestCase):
    def test_tp05_estop_stops_motor_same_scan(self):
        sim = running_sim()
        sim.press_estop(); sim.step()
        self.assertIs(sim.state, State.ESTOP)
        self.assertFalse(sim.motor_run)
        self.assertEqual(sim.belt_speed, 0.0)

    def test_tp06_no_auto_restart_after_estop_release(self):
        sim = running_sim()
        sim.press_estop(); sim.step()
        sim.release_estop(); sim.run(5)
        self.assertIs(sim.state, State.ESTOP)   # release alone: nothing
        sim.press_start(); sim.run(2)
        self.assertIs(sim.state, State.ESTOP)   # start alone: nothing
        sim.press_reset(); sim.step()
        self.assertIs(sim.state, State.IDLE)    # reset -> idle only
        sim.run(2)
        self.assertIs(sim.state, State.IDLE)    # still needs fresh start
        sim.press_start(); sim.run(2)
        self.assertIs(sim.state, State.RUNNING)


class TestJamAndOverload(unittest.TestCase):
    def test_tp07_blocked_sensor_jam_detected(self):
        sim = running_sim(30)
        sim.inject_jam_blocked_sensor()
        for _ in range(int(60 / 0.05)):
            sim.step()
            if sim.state is State.JAMMED:
                break
        self.assertIs(sim.state, State.JAMMED)
        self.assertFalse(sim.motor_run)
        ev = sim.jam_events[-1]
        self.assertIn("PE2 BLOCKED", ev["cause"])
        # 2.0 s blocked timer; sensor blocks ~0.25 s before the wedge
        # point, so wedge-to-stop is slightly under the timer value
        self.assertLessEqual(ev["detection_time_s"], 2.0)
        self.assertGreater(ev["detection_time_s"], 1.0)

    def test_tp08_no_false_jam_in_normal_running(self):
        sim = running_sim(300, seed=42)
        self.assertEqual(sim.jam_events, [])
        self.assertIs(sim.state, State.RUNNING)

    def test_tp09_belt_slip_zero_speed_jam(self):
        sim = running_sim()
        t0 = sim.t
        sim.inject_belt_slip()
        for _ in range(int(30 / 0.05)):
            sim.step()
            if sim.state is State.JAMMED:
                break
        self.assertIs(sim.state, State.JAMMED)
        self.assertAlmostEqual(sim.t - t0, 1.0, delta=0.1)

    def test_tp10_jam_reset_requires_clear_first(self):
        sim = running_sim(30)
        sim.inject_jam_blocked_sensor()
        for _ in range(int(60 / 0.05)):
            sim.step()
            if sim.state is State.JAMMED:
                break
        sim.press_reset(); sim.step()
        self.assertIs(sim.state, State.JAMMED)  # still wedged: no reset
        sim.clear_jam()
        sim.press_reset(); sim.step()
        self.assertIs(sim.state, State.IDLE)
        sim.press_start(); sim.run(3)
        self.assertIs(sim.state, State.RUNNING)

    def test_tp11_overload_contact_trips_fault(self):
        sim = running_sim()
        sim.overload_contact_ok = False
        sim.step()
        self.assertIs(sim.state, State.FAULT)
        self.assertEqual(sim.alarm_code, 110)

    def test_tp12_overload_is_backup_to_jam_detection(self):
        # With jam detection disabled (test only), the thermal model
        # must still protect the motor — just ~25x slower. This is
        # the protection-coordination argument in docs/safety.md.
        sim = running_sim(20, jam_detection_enabled=False)
        sim.inject_jam_blocked_sensor()
        t_jam = None
        for _ in range(int(300 / 0.05)):
            sim.step()
            if t_jam is None and any(p.stuck for p in sim.products):
                t_jam = sim.t
            if sim.state is State.FAULT:
                break
        self.assertIs(sim.state, State.FAULT)
        self.assertGreater(sim.t - t_jam, 20)   # thermal backup is slow
        self.assertLess(sim.t - t_jam, 120)


class TestCountingAndReject(unittest.TestCase):
    def test_tp13_counting_conservation_after_flush(self):
        sim = running_sim(600, seed=42)
        sim.infeed_enable = False
        sim.run(30)
        self.assertEqual(len(sim.products), 0)
        self.assertEqual(sim.in_count, sim.spawned)
        self.assertEqual(sim.spawned,
                         sim.good_count + sim.reject_count)
        self.assertGreater(sim.reject_count, 0)

    def test_tp14_no_double_count_blocked_sensor(self):
        # Slow belt: sensor stays blocked many scans, still one count
        sim = running_sim(60, seed=42, belt_speed_mps=0.1,
                          infeed_period_s=6.0, jam_blocked_time_s=10.0)
        self.assertEqual(sim.in_count, sim.spawned - len(
            [p for p in sim.products if p.x < 0.1]))
        self.assertLessEqual(sim.good_count + sim.reject_count,
                             sim.in_count)

    def test_tp15_reject_only_defective(self):
        sim = ConveyorSim(cfg=Config(defect_rate=0.0), seed=1)
        sim.press_start(); sim.run(120)
        sim.infeed_enable = False; sim.run(30)
        self.assertEqual(sim.reject_count, 0)
        self.assertEqual(sim.good_count, sim.spawned)

        sim = ConveyorSim(cfg=Config(defect_rate=1.0), seed=1)
        sim.press_start(); sim.run(120)
        sim.infeed_enable = False; sim.run(30)
        self.assertEqual(sim.good_count, 0)
        self.assertEqual(sim.reject_count, sim.spawned)
        self.assertEqual(sim.reject_fail_alarms, 0)

    def test_tp16_throughput_matches_theory(self):
        th = theoretical_throughput(Config())
        self.assertAlmostEqual(th["belt_capacity_per_min"], 85.7, places=1)
        self.assertAlmostEqual(th["infeed_rate_per_min"], 50.0)
        self.assertAlmostEqual(th["expected_good_per_min"], 47.5)
        sim = running_sim(600, seed=42)
        # steady-state rolling throughput within 10 % of theory
        self.assertAlmostEqual(sim.rolling_throughput_per_min, 47.5,
                               delta=4.75)


class TestModbus(unittest.TestCase):
    def test_tp17_crc_and_rtu_roundtrip(self):
        # known vector: CRC-16/Modbus of 01 03 00 00 00 0A = 0xCDC5
        self.assertEqual(crc16_modbus(bytes.fromhex("01030000000A")),
                         0xCDC5)
        sim = running_sim(120, seed=42)
        mb = ConveyorModbus(sim)
        req = rtu_frame(1, bytes([4]) + struct.pack(">HH", 0, 12))
        resp = mb.handle_rtu(req)
        self.assertIsNotNone(resp)
        self.assertEqual(crc16_modbus(resp[:-2]),
                         struct.unpack("<H", resp[-2:])[0])
        regs = struct.unpack(">12H", resp[3:-2])
        self.assertTrue(regs[0] & 1)                 # running bit
        self.assertEqual(regs[5], sim.good_count)    # good count lo
        self.assertEqual(regs[9], 500)               # belt 500 mm/s
        # corrupted frame -> silence, per Modbus spec
        bad = bytearray(req); bad[2] ^= 0xFF
        self.assertIsNone(mb.handle_rtu(bytes(bad)))

    def test_tp18_modbus_cannot_override_estop(self):
        sim = running_sim()
        mb = ConveyorModbus(sim)
        sim.press_estop(); sim.step()
        mb.handle_pdu(bytes([6]) + struct.pack(">HH", 0, 1))  # start req
        sim.run(3)
        self.assertIs(sim.state, State.ESTOP)
        self.assertFalse(sim.motor_run)
        # setpoint range checking
        mb.write_holding(1, 5000)   # out of range: ignored
        self.assertEqual(sim.cfg.belt_speed_mps, 0.5)
        mb.write_holding(1, 600)
        self.assertEqual(sim.cfg.belt_speed_mps, 0.6)


if __name__ == "__main__":
    unittest.main()
