"""XL330 A/B servo pair: enable checks, power-on origin and slice output."""

from xl330 import MODE_EXTENDED_POSITION, MODEL_XL330_M077_T, DRIVE_MODE_TIME_BASED, VELOCITY_UNIT_RPM


class ServoError(Exception):
    pass


class XL330PairBackend:
    def __init__(self, bus, a_id, b_id, max_rpm=90.0, auto_extended=True):
        self.bus = bus
        self.ids = (a_id, b_id)
        self.max_rpm = float(max_rpm)
        self.auto_extended = auto_extended
        self.origin = None  # present positions captured at the first enable
        self.enabled = False
        self.limit_rpm = None

    def _check(self, device_id):
        try:
            model = self.bus.ping(device_id)
        except Exception as error:
            raise ServoError("ID{} no reply ({})".format(device_id, error))
        if model != MODEL_XL330_M077_T:
            raise ServoError("ID{} model {} is not XL330-M077-T".format(device_id, model))
        if self.bus.drive_mode(device_id) & DRIVE_MODE_TIME_BASED:
            raise ServoError("ID{} uses time-based profile; set Drive Mode bit2=0".format(device_id))
        if self.bus.operating_mode(device_id) != MODE_EXTENDED_POSITION:
            if not self.auto_extended:
                raise ServoError("ID{} is not in Extended Position Mode".format(device_id))
            self.bus.torque(device_id, False)
            self.bus.set_operating_mode(device_id, MODE_EXTENDED_POSITION)
            if self.bus.operating_mode(device_id) != MODE_EXTENDED_POSITION:
                raise ServoError("ID{} refused Extended Position Mode".format(device_id))
        return self.bus.velocity_limit(device_id) * VELOCITY_UNIT_RPM

    def enable(self):
        """Check both servos, capture the origin once, hold position, torque on.
        Returns the present (a, b) pulse offsets from the origin."""
        limits = [self._check(i) for i in self.ids]
        self.limit_rpm = min(limits) if all(limits) else None
        present = [self.bus.present_position(i) for i in self.ids]
        if self.origin is None:
            self.origin = tuple(present)
        for device_id, position in zip(self.ids, present):
            self.bus.set_profile_acceleration(device_id, 0)
            self.bus.set_profile_velocity(device_id, 1)
            self.bus.set_goal(device_id, position)
            self.bus.torque(device_id, True)
        self.enabled = True
        return present[0] - self.origin[0], present[1] - self.origin[1]

    def max_rev_s(self):
        rpm = self.max_rpm
        if self.limit_rpm:
            rpm = min(rpm, self.limit_rpm)
        return rpm / 60.0

    def move(self, a, b, va, vb):
        if not self.enabled:
            raise ServoError("torque is off")
        self.bus.sync_motion(((self.ids[0], va, self.origin[0] + a), (self.ids[1], vb, self.origin[1] + b)))

    def present(self):
        return tuple(self.bus.present_position(i) - o for i, o in zip(self.ids, self.origin))

    def disable(self):
        self.enabled = False
        for device_id in self.ids:
            try:
                self.bus.torque(device_id, False)
            except Exception:
                pass


class STS3215PairBackend:
    """Feetech STS3215 A/B pair (spare backend, same interface as XL330PairBackend).

    Multi-turn needs EEPROM Phase bit4 (Min/Max angle 0, resolution 1, mode 0).
    Goal positions are sign-magnitude and limited to +-MULTITURN_LIMIT pulses
    (+-7 turns) in absolute servo coordinates.
    """

    velocity_unit_rpm = None  # set in __init__ from feetech.VELOCITY_UNIT_RPM

    def __init__(self, bus, a_id, b_id, max_rpm=40.0, auto_multiturn=False):
        from feetech import MODEL_STS3215, MULTITURN_LIMIT, VELOCITY_UNIT_RPM

        self.bus = bus
        self.ids = (a_id, b_id)
        self.max_rpm = float(max_rpm)
        self.auto_multiturn = auto_multiturn
        self.model = MODEL_STS3215
        self.limit = MULTITURN_LIMIT
        self.velocity_unit_rpm = VELOCITY_UNIT_RPM
        self.origin = None
        self.enabled = False
        # No Velocity Limit register: cap the streamed speed at max_rpm.
        self.limit_rpm = self.max_rpm

    def _check(self, device_id):
        try:
            self.bus.ping(device_id)
            model = self.bus.model(device_id)
        except Exception as error:
            raise ServoError("ID{} no reply ({})".format(device_id, error))
        if model != self.model:
            raise ServoError("ID{} model {} is not STS3215".format(device_id, model))
        cfg = self.bus.multiturn_config(device_id)
        if not cfg["phase"] & 0x10:
            if not self.auto_multiturn:
                raise ServoError("ID{} multi-turn is off (Phase bit4); set STS_AUTO_MULTITURN".format(device_id))
            self.bus.enable_multiturn(device_id)

    def enable(self):
        for i in self.ids:
            self._check(i)
        present = [self.bus.present_position(i) for i in self.ids]
        if self.origin is None:
            self.origin = tuple(present)
        for device_id, position in zip(self.ids, present):
            self.bus.set_goal(device_id, position, 1)
            self.bus.torque(device_id, True)
        self.enabled = True
        return present[0] - self.origin[0], present[1] - self.origin[1]

    def max_rev_s(self):
        return self.max_rpm / 60.0

    def move(self, a, b, va, vb):
        if not self.enabled:
            raise ServoError("torque is off")
        ga, gb = self.origin[0] + a, self.origin[1] + b
        if not (-self.limit <= ga <= self.limit and -self.limit <= gb <= self.limit):
            raise ServoError("goal outside +-{} pulses (multi-turn range)".format(self.limit))
        self.bus.sync_goal(((self.ids[0], va, ga), (self.ids[1], vb, gb)))

    def present(self):
        return tuple(self.bus.present_position(i) - o for i, o in zip(self.ids, self.origin))

    def disable(self):
        self.enabled = False
        for device_id in self.ids:
            try:
                self.bus.torque(device_id, False)
            except Exception:
                pass
