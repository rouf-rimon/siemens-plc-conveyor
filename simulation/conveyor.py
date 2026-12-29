"""Conveyor interlock logic simulation mirroring the PLC program.

States: IDLE -> RUNNING -> (jam / E-stop) -> FAULT -> reset -> IDLE.
This Python model documents/tests the logic; the deployed program is
the Siemens TIA Portal project described in the README.
"""


class Conveyor:
    def __init__(self):
        self.state = "IDLE"

    def start(self, estop=False, guard_closed=True):
        if estop or not guard_closed:
            self.state = "FAULT"
        elif self.state == "IDLE":
            self.state = "RUNNING"
        return self.state

    def jam(self):
        if self.state == "RUNNING":
            self.state = "FAULT"
        return self.state

    def reset(self, estop=False):
        if self.state == "FAULT" and not estop:
            self.state = "IDLE"
        return self.state


if __name__ == "__main__":
    c = Conveyor()
    assert c.start() == "RUNNING"
    assert c.jam() == "FAULT"
    assert c.start() == "FAULT"  # cannot restart from fault
    assert c.reset() == "IDLE"
    assert c.start(estop=True) == "FAULT"
    print("conveyor checks passed")
