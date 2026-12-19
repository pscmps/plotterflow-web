"""Minimal XL330-M077-T access over DYNAMIXEL Protocol 2.0.

Based on pscmps/dynamixel-pio-xl330-m077-t-rp2040 (xl330.py), trimmed to what
the plotter needs and extended with a combined velocity + goal Sync Write.
"""

from dynamixel_protocol import build_packet, parse_status_packet

INST_PING = 0x01
INST_READ = 0x02
INST_WRITE = 0x03
INST_SYNC_WRITE = 0x83
BROADCAST_ID = 0xFE

ADDR_DRIVE_MODE = 10
ADDR_OPERATING_MODE = 11
ADDR_CURRENT_LIMIT = 38
ADDR_VELOCITY_LIMIT = 44
ADDR_TORQUE_ENABLE = 64
ADDR_HARDWARE_ERROR = 70
ADDR_POSITION_P_GAIN = 84
ADDR_GOAL_CURRENT = 102
ADDR_PROFILE_ACCELERATION = 108
ADDR_PROFILE_VELOCITY = 112
ADDR_GOAL_POSITION = 116
ADDR_PRESENT_CURRENT = 126
ADDR_PRESENT_POSITION = 132

MODEL_XL330_M077_T = 1190
MODE_EXTENDED_POSITION = 4
MODE_CURRENT_POSITION = 5  # multi-turn like 4, with Goal Current as a force cap
MULTI_TURN_MODES = (MODE_EXTENDED_POSITION, MODE_CURRENT_POSITION)
POSITION_LIMIT = 1_048_575
VELOCITY_UNIT_RPM = 0.229
DRIVE_MODE_TIME_BASED = 0x04


ATTEMPTS = 4
READ_TIMEOUT_MS = 40   # a 4-byte read takes about 5 ms at 57,600 bps
STATUS_CRC_ERROR = 3  # the servo got a garbled command


class DynamixelStatusError(OSError):
    def __init__(self, device_id, error):
        super().__init__("DYNAMIXEL ID {} error 0x{:02X}".format(device_id, error))
        self.device_id = device_id
        self.error = error


def le16(value):
    return bytes((value & 0xFF, (value >> 8) & 0xFF))


def le32(value):
    value &= 0xFFFFFFFF
    return bytes((value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF, (value >> 24) & 0xFF))


def from_le(data, signed=False):
    value = 0
    for index, byte in enumerate(data):
        value |= byte << (8 * index)
    if signed and value & (1 << (len(data) * 8 - 1)):
        value -= 1 << (len(data) * 8)
    return value


def motion_sync_packet(items):
    """Sync Write Profile Velocity (112) + Goal Position (116) for each ID.

    items: iterable of (device_id, velocity_raw, goal_position).
    """
    params = bytearray(le16(ADDR_PROFILE_VELOCITY) + le16(8))
    count = 0
    for device_id, velocity, goal in items:
        if not 0 <= device_id <= 0xFC:
            raise ValueError("bad ID")
        if not 0 <= velocity <= 32767:
            raise ValueError("velocity out of range")
        if not -POSITION_LIMIT <= goal <= POSITION_LIMIT:
            raise ValueError("goal outside extended range")
        params.append(device_id)
        params.extend(le32(velocity))
        params.extend(le32(goal))
        count += 1
    if not count:
        raise ValueError("no devices")
    return build_packet(BROADCAST_ID, INST_SYNC_WRITE, params)


class XL330Bus:
    def __init__(self, transport):
        self.transport = transport
        self.retries = 0  # replies lost or garbled and asked again (shown by M906)

    def _request(self, device_id, instruction, parameters=b""):
        """One command and its reply. A reply lost to motor noise (a stalled servo
        draws over 1 A next to the data line) is asked for again; every command used
        here sets or reads an absolute value, so repeating it is harmless."""
        for attempt in range(ATTEMPTS):
            try:
                return self._request_once(device_id, instruction, parameters)
            except Exception as error:  # OSError, ProtocolError, CRCError
                code = getattr(error, "error", None)
                if attempt == ATTEMPTS - 1 or (code is not None and code != STATUS_CRC_ERROR):
                    raise  # gone for good, or a real answer from the servo
                self.retries += 1

    def _request_once(self, device_id, instruction, parameters):
        packet = build_packet(device_id, instruction, parameters)
        if instruction == INST_READ:
            response = self.transport.exchange(packet, READ_TIMEOUT_MS)
        else:
            response = self.transport.exchange(packet)
        status = parse_status_packet(response)
        if status["id"] != device_id:
            raise OSError("reply from ID {} instead of {}".format(status["id"], device_id))
        if status["error"]:
            raise DynamixelStatusError(device_id, status["error"])
        return status["parameters"]

    def alert_status(self, device_id):
        """Hardware Error Status, readable while the servo reports an alert (0x80)."""
        packet = build_packet(device_id, INST_READ, le16(ADDR_HARDWARE_ERROR) + le16(1))
        return parse_status_packet(self.transport.exchange(packet))["parameters"][0]

    def ping(self, device_id):
        params = self._request(device_id, INST_PING)
        if len(params) < 3:
            raise OSError("short Ping reply")
        return from_le(params[:2])

    def read(self, device_id, address, size):
        value = self._request(device_id, INST_READ, le16(address) + le16(size))
        if len(value) != size:
            raise OSError("read size mismatch")
        return value

    def write(self, device_id, address, data):
        self._request(device_id, INST_WRITE, le16(address) + bytes(data))

    def torque(self, device_id, enabled):
        self.write(device_id, ADDR_TORQUE_ENABLE, bytes((1 if enabled else 0,)))

    def operating_mode(self, device_id):
        return self.read(device_id, ADDR_OPERATING_MODE, 1)[0]

    def set_operating_mode(self, device_id, mode):
        self.write(device_id, ADDR_OPERATING_MODE, bytes((mode,)))

    def drive_mode(self, device_id):
        return self.read(device_id, ADDR_DRIVE_MODE, 1)[0]

    def velocity_limit(self, device_id):
        return from_le(self.read(device_id, ADDR_VELOCITY_LIMIT, 4))

    def current_limit(self, device_id):
        """EEPROM Current Limit in mA (XL330 unit is 1 mA)."""
        return from_le(self.read(device_id, ADDR_CURRENT_LIMIT, 2))

    def set_goal_current(self, device_id, ma):
        self.write(device_id, ADDR_GOAL_CURRENT, le16(ma))

    def set_position_p_gain(self, device_id, gain):
        self.write(device_id, ADDR_POSITION_P_GAIN, le16(gain))

    def position_p_gain(self, device_id):
        return from_le(self.read(device_id, ADDR_POSITION_P_GAIN, 2))

    def present_current(self, device_id):
        return from_le(self.read(device_id, ADDR_PRESENT_CURRENT, 2), signed=True)

    def hardware_error(self, device_id):
        return self.read(device_id, ADDR_HARDWARE_ERROR, 1)[0]

    def set_profile_acceleration(self, device_id, raw):
        self.write(device_id, ADDR_PROFILE_ACCELERATION, le32(raw))

    def set_profile_velocity(self, device_id, raw):
        self.write(device_id, ADDR_PROFILE_VELOCITY, le32(raw))

    def set_goal(self, device_id, position):
        self.write(device_id, ADDR_GOAL_POSITION, le32(position))

    def present_position(self, device_id):
        return from_le(self.read(device_id, ADDR_PRESENT_POSITION, 4), signed=True)

    def sync_motion(self, items):
        self.transport.write(motion_sync_packet(items))
