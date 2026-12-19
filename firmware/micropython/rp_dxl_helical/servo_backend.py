"""XL330 A/B servo pair: enable checks, power-on origin and slice output."""

from xl330 import MODE_CURRENT_POSITION, MODEL_XL330_M077_T, MULTI_TURN_MODES, DRIVE_MODE_TIME_BASED, VELOCITY_UNIT_RPM


class ServoError(Exception):
    pass


HW_ERRORS = ((0x01, "voltage"), (0x04, "overheat"), (0x10, "electrical"), (0x20, "overload"))


class XL330PairBackend:
    def __init__(self, bus, a_id, b_id, max_rpm=90.0, auto_extended=True,
                 mode=MODE_CURRENT_POSITION, goal_current_ma=1750, p_gain=0):
        if mode not in MULTI_TURN_MODES:
            raise ValueError("mode must be 4 or 5")
        self.bus = bus
        self.ids = (a_id, b_id)
        self.max_rpm = float(max_rpm)
        self.auto_extended = auto_extended
        self.mode = mode
        self.p_gain = int(p_gain)
        self.known = False    # our P gain has been written since power-up
        self.restarted = []   # servos (0 = A, 1 = B) that enable() found restarted
        # Mode 5 only: force cap per servo (mA), clamped to each Current Limit.
        self.goal_current = {i: int(goal_current_ma) for i in self.ids}
        self.current_limits = {}
        self.origin = None  # present positions captured at the first enable
        self.enabled = False
        self.limit_rpm = None

    def _fault(self, device_id, error):
        """ServoError that names a latched hardware error (cleared by servo power)."""
        if getattr(error, "error", 0) & 0x80:
            try:
                bits = self.bus.alert_status(device_id)
                names = "+".join(n for bit, n in HW_ERRORS if bits & bit) or hex(bits)
                return ServoError("ID{} {}: power-cycle servo".format(device_id, names))
            except Exception:
                pass
        return ServoError("ID{} no reply ({})".format(device_id, error))

    def lost_power(self, index):
        """True when the servo restarted since enable(): its RAM (P gain) is back to the
        default. It then has torque off and, as Sync Write has no reply, ignores every
        move without any error."""
        if not self.p_gain:
            return False
        device_id = self.ids[index]
        try:
            return self.bus.position_p_gain(device_id) != self.p_gain
        except Exception as error:
            raise self._fault(device_id, error)

    def present_one(self, index):
        """Pulse offset of servo A (0) or B (1) from the origin."""
        device_id = self.ids[index]
        try:
            return self.bus.present_position(device_id) - self.origin[index]
        except Exception as error:
            raise self._fault(device_id, error)

    def _check(self, device_id):
        try:
            model = self.bus.ping(device_id)
        except Exception as error:
            raise self._fault(device_id, error)
        if model != MODEL_XL330_M077_T:
            raise ServoError("ID{} model {} is not XL330-M077-T".format(device_id, model))
        if self.bus.drive_mode(device_id) & DRIVE_MODE_TIME_BASED:
            raise ServoError("ID{} uses time-based profile; set Drive Mode bit2=0".format(device_id))
        if self.bus.operating_mode(device_id) != self.mode:
            if not self.auto_extended:
                raise ServoError("ID{} is not in Operating Mode {}".format(device_id, self.mode))
            self.bus.torque(device_id, False)  # EEPROM: torque must be off
            self.bus.set_operating_mode(device_id, self.mode)
            if self.bus.operating_mode(device_id) != self.mode:
                raise ServoError("ID{} refused Operating Mode {}".format(device_id, self.mode))
        if self.mode == MODE_CURRENT_POSITION:
            self.current_limits[device_id] = self.bus.current_limit(device_id)
        return self.bus.velocity_limit(device_id) * VELOCITY_UNIT_RPM

    def enable(self):
        """Check both servos, capture the origin once, hold position, torque on.
        Returns the present (a, b) pulse offsets from the origin."""
        limits = [self._check(i) for i in self.ids]
        self.limit_rpm = min(limits) if all(limits) else None
        self.restarted = [k for k in (0, 1) if self.known and self.lost_power(k)]
        present = [self.bus.present_position(i) for i in self.ids]
        if self.origin is None:
            self.origin = tuple(present)
        for device_id, position in zip(self.ids, present):
            self._write_current(device_id)
            if self.p_gain:
                self.bus.set_position_p_gain(device_id, self.p_gain)
            self.bus.set_profile_acceleration(device_id, 0)
            self.bus.set_profile_velocity(device_id, 1)
            self.bus.set_goal(device_id, position)
            self.bus.torque(device_id, True)
        self.enabled = True
        self.known = True
        return present[0] - self.origin[0], present[1] - self.origin[1]

    def _write_current(self, device_id):
        if self.mode != MODE_CURRENT_POSITION:
            return
        limit = self.current_limits.get(device_id)
        value = max(1, self.goal_current[device_id])
        if limit:
            value = min(value, limit)
        self.goal_current[device_id] = value
        self.bus.set_goal_current(device_id, value)

    def set_current(self, ma, device_id=None):
        """Change the force cap (mA) of one or both servos. RAM, allowed with torque on."""
        if self.mode != MODE_CURRENT_POSITION:
            raise ServoError("current cap needs Operating Mode 5")
        for i in ((device_id,) if device_id is not None else self.ids):
            self.goal_current[i] = int(ma)
            if self.enabled or i in self.current_limits:
                self._write_current(i)

    def present_current(self):
        return tuple(self.bus.present_current(i) for i in self.ids)

    def max_rev_s(self):
        rpm = self.max_rpm
        if self.limit_rpm:
            rpm = min(rpm, self.limit_rpm)
        return rpm / 60.0

    def move(self, a, b, va, vb):
        if not self.enabled:
            raise ServoError("torque is off")
        self.bus.sync_motion(((self.ids[0], va, self.origin[0] + a), (self.ids[1], vb, self.origin[1] + b)))

    def set_origin(self, a=0, b=0):
        """Make the current place the origin. Torque on: the commanded offsets
        (a, b) keep the goals unchanged, so nothing jumps. Torque off: read it."""
        if self.enabled:
            self.origin = (self.origin[0] + a, self.origin[1] + b)
        else:
            self.origin = tuple(self.bus.present_position(i) for i in self.ids)

    def present(self):
        return self.present_one(0), self.present_one(1)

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

    def set_origin(self, a=0, b=0):
        """Make the current place the origin. Torque on: the commanded offsets
        (a, b) keep the goals unchanged, so nothing jumps. Torque off: read it."""
        if self.enabled:
            self.origin = (self.origin[0] + a, self.origin[1] + b)
        else:
            self.origin = tuple(self.bus.present_position(i) for i in self.ids)

    def present(self):
        return tuple(self.bus.present_position(i) - o for i, o in zip(self.ids, self.origin))

    def disable(self):
        self.enabled = False
        for device_id in self.ids:
            try:
                self.bus.torque(device_id, False)
            except Exception:
                pass
