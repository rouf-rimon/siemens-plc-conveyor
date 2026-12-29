#!/usr/bin/env python3
"""Modbus register map + RTU/TCP frame simulator for the conveyor.

The S7-1200 exposes the conveyor to SCADA/MES over Modbus TCP
(MB_SERVER in TIA Portal) or RTU via a CM 1241 RS-485 module. This
module defines that register map and builds/parses real Modbus
frames (CRC-16/Modbus verified) against the Python simulator state.

Safety rule baked into the map: Modbus can *request* start/stop/
reset, but every request still passes the hardwired permissives
(E-stop, guard, overload contact). There is deliberately no Modbus
bit that can override the safety chain — safety is never networked
through a non-safety protocol.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "simulator"))
from conveyor_sim import ConveyorSim, State  # noqa: E402

# Register map (0-based protocol addresses; add 40001/30001/1/10001
# for the classic Modicon notation). Full table: docs/io-list.md.
# Holding registers (FC03 read / FC06, FC16 write) — commands & setpoints
HR_CMD = 0            # bit0 start req, bit1 stop req, bit2 reset req
HR_SPEED_SET_MM_S = 1  # belt speed setpoint 100..1000 mm/s
HR_JAM_TIME_X10 = 2    # jam blocked-sensor time, 0.1 s units
# Input registers (FC04, read-only) — status & production data
IR_STATUS_WORD = 0    # bits: 0 running 1 jammed 2 estop 3 fault
                      #       4 guard ok 5 downstream ready 6 diverter
IR_ALARM_CODE = 1
IR_IN_COUNT_HI, IR_IN_COUNT_LO = 2, 3       # 32-bit, high word first
IR_GOOD_COUNT_HI, IR_GOOD_COUNT_LO = 4, 5
IR_REJECT_COUNT_HI, IR_REJECT_COUNT_LO = 6, 7
IR_THROUGHPUT_X10 = 8       # good products/min x10
IR_BELT_SPEED_MM_S = 9
IR_MOTOR_CURRENT_X100 = 10  # A x100
IR_REJECT_RATE_X100 = 11    # % x100
# Coils (FC01/FC05) and discrete inputs (FC02)
COIL_START, COIL_STOP, COIL_RESET = 0, 1, 2
DI_PE1, DI_PE2, DI_PE3, DI_PE4 = 0, 1, 2, 3
DI_ESTOP_OK, DI_GUARD, DI_OVERLOAD_OK = 4, 5, 6

STATE_BITS = {State.RUNNING: 0, State.JAMMED: 1,
              State.ESTOP: 2, State.FAULT: 3}


def crc16_modbus(data: bytes) -> int:
    """CRC-16/Modbus (poly 0xA001 reflected, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def rtu_frame(unit: int, pdu: bytes) -> bytes:
    body = bytes([unit]) + pdu
    return body + struct.pack("<H", crc16_modbus(body))


def tcp_frame(tid: int, unit: int, pdu: bytes) -> bytes:
    return struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit) + pdu


class ConveyorModbus:
    """Register bank backed by a live ConveyorSim instance."""

    def __init__(self, sim: ConveyorSim, unit_id: int = 1) -> None:
        self.sim = sim
        self.unit_id = unit_id
        self.holding = [0] * 16
        self.holding[HR_SPEED_SET_MM_S] = int(
            sim.cfg.belt_speed_mps * 1000)
        self.holding[HR_JAM_TIME_X10] = int(
            sim.cfg.jam_blocked_time_s * 10)

    # --- register views, refreshed from sim state on every read ---
    def input_registers(self) -> list[int]:
        s, m = self.sim, self.sim.metrics()
        status = 0
        if s.state in STATE_BITS:
            status |= 1 << STATE_BITS[s.state]
        if s.guard_closed:
            status |= 1 << 4
        if s.downstream_ready:
            status |= 1 << 5
        if s.diverter_out:
            status |= 1 << 6
        regs = [0] * 16
        regs[IR_STATUS_WORD] = status
        regs[IR_ALARM_CODE] = s.alarm_code
        for hi, val in ((IR_IN_COUNT_HI, s.in_count),
                        (IR_GOOD_COUNT_HI, s.good_count),
                        (IR_REJECT_COUNT_HI, s.reject_count)):
            regs[hi] = (val >> 16) & 0xFFFF
            regs[hi + 1] = val & 0xFFFF
        regs[IR_THROUGHPUT_X10] = int(
            s.rolling_throughput_per_min * 10)
        regs[IR_BELT_SPEED_MM_S] = int(s.belt_speed * 1000)
        regs[IR_MOTOR_CURRENT_X100] = int(s.motor_current_a * 100)
        regs[IR_REJECT_RATE_X100] = int(m["reject_rate_pct"] * 100)
        return regs

    def discrete_inputs(self) -> list[bool]:
        s = self.sim
        return [s.pe1, s.pe2, s.pe3, s.pe4, s.estop_ok,
                s.guard_closed, s.overload_contact_ok]

    def coils(self) -> list[bool]:
        cmd = self.holding[HR_CMD]
        return [bool(cmd & 1), bool(cmd & 2), bool(cmd & 4)]

    # --- writes: requests only, permissives still enforced by sim ---
    def write_holding(self, addr: int, value: int) -> None:
        if addr == HR_CMD:
            if value & 1:
                self.sim.press_start()
            if value & 2:
                self.sim.press_stop()
            if value & 4:
                self.sim.press_reset()
            self.holding[HR_CMD] = 0  # momentary command, auto-clear
        elif addr == HR_SPEED_SET_MM_S and 100 <= value <= 1000:
            self.holding[addr] = value
            self.sim.cfg.belt_speed_mps = value / 1000.0
        elif addr == HR_JAM_TIME_X10 and 5 <= value <= 100:
            self.holding[addr] = value
            self.sim.cfg.jam_blocked_time_s = value / 10.0

    def write_coil(self, addr: int, on: bool) -> None:
        if not on:
            return
        {COIL_START: self.sim.press_start,
         COIL_STOP: self.sim.press_stop,
         COIL_RESET: self.sim.press_reset}.get(addr, lambda: None)()

    # --- PDU handling: FC01/02/03/04/05/06, exceptions 01/02 ---
    def handle_pdu(self, pdu: bytes) -> bytes:
        fc = pdu[0]
        try:
            if fc in (1, 2):
                addr, qty = struct.unpack(">HH", pdu[1:5])
                bits = self.coils() if fc == 1 else self.discrete_inputs()
                if addr + qty > len(bits):
                    return bytes([fc | 0x80, 0x02])
                packed = bytearray((qty + 7) // 8)
                for i in range(qty):
                    if bits[addr + i]:
                        packed[i // 8] |= 1 << (i % 8)
                return bytes([fc, len(packed)]) + bytes(packed)
            if fc in (3, 4):
                addr, qty = struct.unpack(">HH", pdu[1:5])
                regs = (self.holding if fc == 3
                        else self.input_registers())
                if addr + qty > len(regs):
                    return bytes([fc | 0x80, 0x02])
                return (bytes([fc, qty * 2])
                        + struct.pack(f">{qty}H", *regs[addr:addr + qty]))
            if fc == 5:
                addr, val = struct.unpack(">HH", pdu[1:5])
                self.write_coil(addr, val == 0xFF00)
                return pdu[:5]
            if fc == 6:
                addr, val = struct.unpack(">HH", pdu[1:5])
                self.write_holding(addr, val)
                return pdu[:5]
        except (struct.error, IndexError):
            return bytes([fc | 0x80, 0x03])
        return bytes([fc | 0x80, 0x01])  # illegal function

    def handle_rtu(self, frame: bytes) -> bytes | None:
        if len(frame) < 4 or frame[0] != self.unit_id:
            return None
        if crc16_modbus(frame[:-2]) != struct.unpack("<H", frame[-2:])[0]:
            return None  # bad CRC: slave stays silent (per spec)
        return rtu_frame(self.unit_id, self.handle_pdu(frame[1:-2]))


def _hex(b: bytes) -> str:
    return " ".join(f"{x:02X}" for x in b)


if __name__ == "__main__":
    sim = ConveyorSim(seed=42)
    mb = ConveyorModbus(sim)
    sim.press_start()
    sim.run(120)  # 2 min of production
    print("state:", sim.state.value, "| good:", sim.good_count,
          "| rejects:", sim.reject_count)
    # FC04 read input registers 0..11 over RTU
    req = rtu_frame(1, bytes([4]) + struct.pack(">HH", 0, 12))
    resp = mb.handle_rtu(req)
    print("RTU req :", _hex(req))
    print("RTU resp:", _hex(resp))
    regs = struct.unpack(">12H", resp[3:-2])
    print("status word 0x%04X  alarm %d  in %d  good %d  reject %d"
          % (regs[0], regs[1], regs[3], regs[5], regs[7]))
    print("throughput %.1f/min  belt %d mm/s  motor %.2f A  "
          "reject rate %.2f %%" % (regs[8] / 10, regs[9],
                                   regs[10] / 100, regs[11] / 100))
    # Modbus start request while E-stop pressed must NOT start the line
    sim.press_estop(); sim.step()
    mb.handle_pdu(bytes([6]) + struct.pack(">HH", HR_CMD, 1))
    sim.step()
    print("Modbus start during E-stop -> state:", sim.state.value,
          "(safety chain wins, as designed)")
