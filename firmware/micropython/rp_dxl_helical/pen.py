"""Hobby PWM pen servo (50 Hz, pulse width in microseconds)."""

from clock import ticks_add, ticks_diff

try:
    from machine import Pin, PWM
except ImportError:  # host tests
    Pin = PWM = None


class Pen:
    def __init__(self, pin, frequency=50, up_us=1400, down_us=1000, delay_ms=150, back_us=0):
        self.back_us = int(back_us)  # overshoot of a lift, taken back by tick()
        self._settle = None          # None, or the tick time when to come back (-1: not started)
        self.up_us, self.down_us, self.delay_ms = int(up_us), int(down_us), int(delay_ms)
        self.period_us = 1_000_000 // frequency
        self.pwm = PWM(Pin(pin)) if PWM else None
        if self.pwm:
            self.pwm.freq(frequency)
        self.is_down = None
        self.us = None
        self.up()

    def set_us(self, value):
        value = max(500, min(2500, int(value)))
        self.us = value
        self._settle = None
        if self.pwm:
            if hasattr(self.pwm, "duty_ns"):
                self.pwm.duty_ns(value * 1000)
            else:
                self.pwm.duty_u16(value * 65535 // self.period_us)

    def up(self):
        """Lift. Going slightly past the target and coming back lets the servo stop
        with its gears unloaded instead of humming against the pen spring."""
        if self.is_down is False and self.us == self.up_us:
            return  # already resting there
        self.is_down = False
        if self.back_us:
            self.set_us(self.up_us + (self.back_us if self.up_us > self.down_us else -self.back_us))
            self._settle = -1
        else:
            self.set_us(self.up_us)

    def tick(self, now_ms):
        if self._settle is None:
            return
        if self._settle == -1:
            self._settle = ticks_add(now_ms, self.delay_ms)
        elif ticks_diff(now_ms, self._settle) >= 0:
            self.set_us(self.up_us)

    def down(self):
        self.set_us(self.down_us)
        self.is_down = True
