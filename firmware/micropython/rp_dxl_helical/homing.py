"""Homing against the mechanism's end walls ($H): gantry (X) first, then carriage (Y).

Each axis runs towards its minus end with a reduced Goal Current. The wall is
found when the servo stops while the command runs ahead of it. The axis backs
off and touches again slowly until two slow touches in a row agree (the fast one
only finds the wall; it wedges in deeper), so a tight spot or a jam ends in an error instead of a wrong origin. The origin changes only after
both axes succeed.
"""

from clock import ticks_add, ticks_diff
from servo_backend import ServoError

SAMPLE_MS = 40        # one 4-byte read (about 5 ms at 57,600 bps) per sample
STILL_MM = 0.04       # standing still = less than this between samples
STALL_SAMPLES = (2, 6)  # X, Y: a tight carriage may hesitate before it starts
MAX_SPOTS = 4         # tight spots passed on the way to one wall
SETTLE_MM = (0.5, 1.5)  # X, Y: back-off must end this close to the command...
SETTLE_MS = 1500      # ...within this time after its nominal end
BACKOFF_MM = (3.0, 4.0)  # X, Y
PAST_MM = 4.0         # slow touch: search this far beyond the back-off
MIN_RUN_MM = 1.0      # a slow touch that got less far never left its place
AGREE_MM = 0.3        # two slow touches in a row must agree this well
MAX_TOUCHES = 5


class HomeError(ValueError):
    pass


class Homing:
    def __init__(self, controller):
        self.c = controller
        self.m = controller.motion
        self.be = controller.backend
        self.caps = dict(self.be.goal_current)
        self.gen = self._run()

    def step(self):
        """Advance a little. True when homed; HomeError / ServoError on failure."""
        try:
            next(self.gen)
            return False
        except StopIteration:
            self._restore()
            return True
        except HomeError:
            self.cancel()
            raise
        except ServoError:
            self.be.goal_current = self.caps  # torque goes off; written on the next enable
            raise
        except OSError as error:  # bus trouble while writing the force cap
            self.be.goal_current = self.caps
            raise ServoError(str(error))

    def cancel(self):
        """Stop pushing first, then give the normal force cap back."""
        self._sync()
        self._restore()

    def _restore(self):
        for device_id, ma in self.caps.items():
            self.be.set_current(ma, device_id)

    def _sync(self):
        """Take the real servo positions as the commanded ones (releases the push)."""
        self.m.stop()
        a, b = self.be.present()
        x, y = self.be_xy(a, b)
        self.m.set_position(x, y)
        self.be.move(a, b, 20, 20)

    def be_xy(self, a, b):
        return self.m.kin.to_xy(a, b)

    def _wait(self, ms):
        end = ticks_add(self.c.now(), ms)
        while ticks_diff(self.c.now(), end) < 0:
            yield

    def _go(self, axis, distance, speed):
        x, y = self.m.x, self.m.y
        self.m.enqueue(x + (distance if axis == 0 else 0.0), y + (distance if axis else 0.0), speed)

    def _touch(self, axis, distance, speed):
        """Run towards minus until the servo stalls; the wall is then self.wall
        (None: ran the whole distance without one)."""
        start = self.m.y if axis else self.m.x
        servo = 1 - axis  # X is servo B (index 1); Y alone turns only servo A (index 0)
        mm = self.m.kin.lead / self.m.kin.ppr
        cfg = self.c.cfg
        lag = cfg.HOME_LAG_Y_MM if axis else cfg.HOME_LAG_X_MM
        self._cap(cfg.HOME_CURRENT_Y_MA if axis else cfg.HOME_CURRENT_X_MA)
        self._go(axis, -distance, speed)
        last = self.be.present_one(servo)
        still = 0
        while True:
            for _ in self._wait(SAMPLE_MS):
                yield
            now = self.be.present_one(servo)
            goal = self.m.last_pulses[servo]
            if abs(now - last) * mm >= STILL_MM:
                still = 0
            elif abs(goal - now) * mm > lag:
                still += 1
                if still >= STALL_SAMPLES[axis]:
                    break
            elif not self.m.busy():
                self._sync()
                self.wall = None
                return
            last = now
        self._sync()
        self.wall = self.m.y if axis else self.m.x
        self.ran = start - self.wall  # how far it really got

    def _cap(self, ma):
        for device_id in self.be.ids:
            self.be.set_current(min(self.caps[device_id], ma), device_id)

    def _push(self, axis, distance, speed, ma):
        """One goal for the whole distance (30 ms slices never build up the force
        needed to leave a wedge); returns when it arrives or after SETTLE_MS."""
        self._cap(ma)
        m = self.m
        seconds = abs(distance) / speed
        old = m.last_pulses
        m.set_position(m.x + (0.0 if axis else distance), m.y + (distance if axis else 0.0))
        a, b = m.last_pulses
        self.be.move(a, b, m.velocity_raw(a - old[0], seconds), m.velocity_raw(b - old[1], seconds))
        servo = 1 - axis
        mm = m.kin.lead / m.kin.ppr
        end = ticks_add(self.c.now(), int(seconds * 1000) + SETTLE_MS)
        while ticks_diff(self.c.now(), end) < 0:
            for _ in self._wait(SAMPLE_MS):
                yield
            if abs(m.last_pulses[servo] - self.be.present_one(servo)) * mm < 0.1:
                break

    def _free_carriage(self):
        """While the gantry pushes against its wall, shaft A runs slightly ahead and
        shoves the carriage; at an end stop that wedges the cross screw and blocks
        the gantry too. Move the carriage a little first, whichever way it can go."""
        cfg = self.c.cfg
        speed = cfg.HOME_FEED_MM_MIN / 60.0
        step = BACKOFF_MM[1]
        for distance, ma in ((-step, cfg.HOME_CURRENT_Y_MA), (step, cfg.HOME_CURRENT_Y_MA),
                             (-step, cfg.HOME_BACKOFF_Y_MA), (step, cfg.HOME_BACKOFF_Y_MA)):
            before = self.m.y
            for _ in self._push(1, distance, speed, ma):
                yield
            self._sync()
            if abs(self.m.y - before) > step - SETTLE_MM[1]:
                return
        raise HomeError("home:Y blocked")

    def _away(self, axis, distance, speed):
        # More force than the touch: pulls out of a wedge.
        ma = self.c.cfg.HOME_BACKOFF_Y_MA if axis else self.c.cfg.HOME_BACKOFF_X_MA
        for _ in self._push(axis, distance, speed, ma):
            yield
        a, b = self.be.present()
        x, y = self.be_xy(a, b)
        short = (self.m.y - y) if axis else (self.m.x - x)
        if abs(short) > SETTLE_MM[axis]:
            # ran: distance before the stall; back: real / wanted back-off;
            # lag and mA per servo tell which shaft is tight.
            mm = self.m.kin.lead / self.m.kin.ppr
            ga, gb = self.m.last_pulses
            ia, ib = self.be.present_current()
            raise HomeError("home:{} stuck ran {:.1f} back {:.1f}/{:.1f} lag A{:.1f} B{:.1f} mm, A{} B{} mA".format(
                "XY"[axis], self.ran, distance - short, distance, (ga - a) * mm, (gb - b) * mm, ia, ib))

    def _axis(self, axis, travel, offset):
        cfg = self.c.cfg
        fast, slow = cfg.HOME_FEED_MM_MIN / 60.0, cfg.HOME_SLOW_MM_MIN / 60.0
        name = "XY"[axis]
        back = BACKOFF_MM[axis]
        first = None
        seen = []  # slow touches relative to the fast one; minus = farther
        spots = 0
        while True:
            if first is None:
                for _ in self._touch(axis, travel, fast):
                    yield
                if self.wall is None:
                    raise HomeError("home:{} no wall".format(name))
                first = self.wall
                seen = []
            for _ in self._away(axis, back, fast):
                yield
            for _ in self._touch(axis, back + PAST_MM, slow):
                yield
            if self.wall is None:  # went through: that was a tight spot, look further
                first = None
                spots += 1
                if spots > MAX_SPOTS:
                    raise HomeError("home:{} tight in {} places".format(name, spots))
                continue
            if self.ran < MIN_RUN_MM:  # friction, not a wall: never take it as the origin
                raise HomeError("home:{} too tight, moved {:.1f} mm".format(name, self.ran))
            seen.append(self.wall - first)
            if len(seen) > 1 and abs(seen[-1] - seen[-2]) <= AGREE_MM:
                break
            if len(seen) >= MAX_TOUCHES:
                raise HomeError("home:{} touches differ {} mm".format(
                    name, " ".join("{:+.2f}".format(v) for v in seen)))
        # Leave the wall completely (proves it is not wedged), then come back to the offset.
        for _ in self._away(axis, back, fast):
            yield
        for _ in self._away(axis, offset - back, slow):
            yield

    def _run(self):
        c, cfg = self.c, self.c.cfg
        c.pen.up()
        c.z = 1.0
        for _ in self._wait(c.pen.delay_ms):
            yield
        c.enable()  # always: re-checks both servos (they may have lost power)
        for _ in self._free_carriage():
            yield
        for axis, travel, offset in ((0, cfg.HOME_TRAVEL_X_MM, cfg.HOME_OFFSET_X_MM),
                                     (1, cfg.HOME_TRAVEL_Y_MM, cfg.HOME_OFFSET_Y_MM)):
            for _ in self._axis(axis, travel, offset):
                yield
        c.set_origin_here()
