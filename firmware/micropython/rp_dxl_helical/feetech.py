"""Feetech STS/SCS protocol (STS3215) over the PIO half-duplex transport.

Packet: FF FF ID LEN INST PARAM... CHK, LEN = len(PARAM) + 2,
CHK = ~(ID + LEN + INST + sum(PARAM)) & 0xFF. Same wire as DYNAMIXEL 1.0.
Ported from the C implementation in
pscmps/dynamixel-pio-xl330-m077-t-rp2040 (pico-sdk-rp2040-geek-sts3215),
which was verified on RP2040/RP2350-GEEK GP2 at 1 Mbps.
"""

try:
    import time

    ticks_ms = time.ticks_ms
    ticks_diff = time.ticks_diff
    ticks_add = time.ticks_add
    sleep_us = time.sleep_us
except AttributeError:  # CPython host tests
    import time

    def ticks_ms():
        return int(time.monotonic() * 1000)

    def ticks_diff(a, b):
        return a - b

    def ticks_add(a, b):
        return a + b

    def sleep_us(us):
        pass


BROADCAST_ID = 0xFE
INST_PING = 0x01
INST_READ = 0x02
INST_WRITE = 0x03
INST_SYNC_WRITE = 0x83

ADDR_MODEL = 3
ADDR_MIN_ANGLE_LIMIT = 9
ADDR_MAX_ANGLE_LIMIT = 11
ADDR_PHASE = 18
ADDR_ANGLE_RESOLUTION = 30
ADDR_OPERATING_MODE = 33
ADDR_TORQUE_ENABLE = 40
ADDR_ACCELERATION = 41  # 41 acc, 42-43 goal, 44-45 time, 46-47 speed
ADDR_LOCK = 55
ADDR_PRESENT_POSITION = 56
ADDR_PRESENT_VOLTAGE = 62
ADDR_PRESENT_TEMPERATURE = 63

MODEL_STS3215 = 777
PHASE_MULTITURN = 0x10
PULSES_PER_REV = 4096
MULTITURN_LIMIT = 28672      # +-7 turns (sign-magnitude goal position)
VELOCITY_UNIT_RPM = 60.0 / PULSES_PER_REV  # speed register is steps/s
SPEED_MAX_RAW = 32767


class FeetechError(OSError):
    pass


def checksum(body):
    return (~sum(body)) & 0xFF


def build_packet(device_id, instruction, params=b""):
    body = bytes((device_id, len(params) + 2, instruction)) + bytes(params)
    return b"\xff\xff" + body + bytes((checksum(body),))


def encode_position(value):
    """Sign-magnitude 16 bit (bit15 = negative), as used by STS multi-turn."""
    value = int(value)
    if value < -0x7FFF or value > 0x7FFF:
        raise FeetechError("position {} out of range".format(value))
    return ((-value) | 0x8000) if value < 0 else value


def decode_position(raw):
    magnitude = raw & 0x7FFF
    return -magnitude if raw & 0x8000 else magnitude


def le16(value):
    value &= 0xFFFF
    return bytes((value & 0xFF, value >> 8))


def parse_status(packet, expected_id):
    if len(packet) < 6 or packet[0] != 0xFF or packet[1] != 0xFF:
        raise FeetechError("bad header")
    total = packet[3] + 4
    if len(packet) != total:
        raise FeetechError("length mismatch")
    if checksum(packet[2:total - 1]) != packet[total - 1]:
        raise FeetechError("checksum")
    if packet[2] != expected_id:
        raise FeetechError("reply from ID {} instead of {}".format(packet[2], expected_id))
    return packet[4], bytes(packet[5:total - 1])


class FeetechBus:
    def __init__(self, transport, timeout_ms=20):
        self.transport = transport
        self.timeout_ms = timeout_ms

    def _read_packet(self):
        deadline = ticks_add(ticks_ms(), self.timeout_ms)
        buf = bytearray()
        while ticks_diff(deadline, ticks_ms()) > 0:
            chunk = self.transport.read_available()
            if chunk:
                buf.extend(chunk)
                # Drop bytes until FF FF.
                while len(buf) >= 2 and not (buf[0] == 0xFF and buf[1] == 0xFF):
                    buf = buf[1:]
                # FF FF FF ...: an ID is never 0xFF, so skip extra FFs.
                while len(buf) >= 3 and buf[2] == 0xFF:
                    buf = buf[1:]
                if len(buf) >= 4:
                    total = buf[3] + 4
                    if total < 6 or total > 64:
                        raise FeetechError("bad length {}".format(total))
                    if len(buf) >= total:
                        return bytes(buf[:total])
            else:
                sleep_us(20)
        raise FeetechError("Feetech response timeout ({} ms)".format(self.timeout_ms))

    def _request(self, device_id, instruction, params=b""):
        self.transport.write(build_packet(device_id, instruction, params))
        error, data = parse_status(self._read_packet(), device_id)
        return error, data

    def ping(self, device_id):
        error, _ = self._request(device_id, INST_PING)
        return error

    def read(self, device_id, address, size):
        error, data = self._request(device_id, INST_READ, bytes((address, size)))
        if len(data) != size:
            raise FeetechError("read size mismatch")
        return data

    def read_u8(self, device_id, address):
        return self.read(device_id, address, 1)[0]

    def read_u16(self, device_id, address):
        data = self.read(device_id, address, 2)
        return data[0] | (data[1] << 8)

    def write(self, device_id, address, data):
        error, _ = self._request(device_id, INST_WRITE, bytes((address,)) + bytes(data))
        if error:
            raise FeetechError("ID{} status 0x{:02X}".format(device_id, error))

    def write_u8(self, device_id, address, value):
        self.write(device_id, address, bytes((value & 0xFF,)))

    # ----- STS3215 helpers ------------------------------------------------
    def model(self, device_id):
        return self.read_u16(device_id, ADDR_MODEL)

    def torque(self, device_id, enabled):
        self.write_u8(device_id, ADDR_TORQUE_ENABLE, 1 if enabled else 0)

    def present_position(self, device_id):
        return decode_position(self.read_u16(device_id, ADDR_PRESENT_POSITION))

    def multiturn_config(self, device_id):
        return {
            "min": self.read_u16(device_id, ADDR_MIN_ANGLE_LIMIT),
            "max": self.read_u16(device_id, ADDR_MAX_ANGLE_LIMIT),
            "phase": self.read_u8(device_id, ADDR_PHASE),
            "resolution": self.read_u8(device_id, ADDR_ANGLE_RESOLUTION),
            "mode": self.read_u8(device_id, ADDR_OPERATING_MODE),
        }

    def enable_multiturn(self, device_id):
        """EEPROM: set Phase bit4. Requires Min/Max angle 0, resolution 1, mode 0."""
        cfg = self.multiturn_config(device_id)
        if cfg["min"] or cfg["max"] or cfg["resolution"] != 1 or cfg["mode"] != 0:
            raise FeetechError("ID{} multi-turn prerequisites not met: {}".format(device_id, cfg))
        if cfg["phase"] & PHASE_MULTITURN:
            return False
        self.torque(device_id, False)
        self.write_u8(device_id, ADDR_LOCK, 0)
        try:
            self.write_u8(device_id, ADDR_PHASE, cfg["phase"] | PHASE_MULTITURN)
        finally:
            try:
                # Some units apply LOCK before replying; verify by readback.
                self.write_u8(device_id, ADDR_LOCK, 1)
            except FeetechError:
                pass
        if self.read_u8(device_id, ADDR_PHASE) & PHASE_MULTITURN == 0:
            raise FeetechError("ID{} refused multi-turn".format(device_id))
        return True

    def set_goal(self, device_id, position, speed_raw, acceleration=0):
        data = bytes((acceleration & 0xFF,)) + le16(encode_position(position)) + le16(0) + le16(speed_raw)
        self.write(device_id, ADDR_ACCELERATION, data)

    def sync_goal(self, items, acceleration=0):
        """items: ((id, speed_raw, position), ...). Broadcast, no reply."""
        params = bytearray((ADDR_ACCELERATION, 7))
        for device_id, speed_raw, position in items:
            params.append(device_id)
            params.append(acceleration & 0xFF)
            params.extend(le16(encode_position(position)))
            params.extend(le16(0))
            params.extend(le16(max(1, min(SPEED_MAX_RAW, int(speed_raw)))))
        self.transport.write(build_packet(BROADCAST_ID, INST_SYNC_WRITE, params))
