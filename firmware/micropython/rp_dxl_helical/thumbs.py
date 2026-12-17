"""Pen-path thumbnails of SD G-code files, stored as 1-bit BMP files.

<sd>/thumbs/<name>.bmp, 160x80, the whole work area scaled to fit (pen-down
moves only). The BMP rows are bottom-up like G-code Y, so the drawing buffer
(MONO_HLSB, 20 bytes per row = BMP stride, row 0 = lowest Y) is written as-is
and opens in any image viewer (black lines on white).

Thumbnails are only built on the device while it is idle (ui.UI, Builder),
for uploaded files and files copied onto the card alike, so transfers keep
their full speed; sdstore just removes a picture that no longer matches.

The header keeps what the thumbnail was made from, so a stale one (file
replaced on a PC, work area changed) is rebuilt:
  bfReserved1/2   size of the G-code file in bytes
  biXPelsPerMeter LAYOUT key (size + work area)
"""

import os
import struct

from gcode import parse, strip_comments

W = 160
H = 80
STRIDE = W // 8           # 20 bytes, already a multiple of 4 (BMP row padding)
HEADER = 62               # file header 14 + info header 40 + palette 8
DIR = "thumbs"
INCH = 25.4

try:
    import micropython  # @micropython.native must be spelled out for the compiler
except ImportError:  # CPython host tests
    class micropython:
        @staticmethod
        def native(fn):
            return fn

try:
    import framebuf

    def _canvas(buf):
        return framebuf.FrameBuffer(buf, W, H, framebuf.MONO_HLSB)
except ImportError:  # CPython host tests
    framebuf = None

    class _PyCanvas:
        def __init__(self, buf):
            self.buf = buf

        def pixel(self, x, y, c=None):
            i = y * STRIDE + (x >> 3)
            bit = 0x80 >> (x & 7)
            if c is None:
                return 1 if self.buf[i] & bit else 0
            if c:
                self.buf[i] |= bit
            else:
                self.buf[i] &= ~bit & 0xFF

        def line(self, x0, y0, x1, y1, c):
            dx, dy = abs(x1 - x0), -abs(y1 - y0)
            sx = 1 if x0 < x1 else -1
            sy = 1 if y0 < y1 else -1
            err = dx + dy
            while True:
                if 0 <= x0 < W and 0 <= y0 < H:
                    self.pixel(x0, y0, c)
                if x0 == x1 and y0 == y1:
                    return
                e2 = 2 * err
                if e2 >= dy:
                    err += dy
                    x0 += sx
                if e2 <= dx:
                    err += dx
                    y0 += sy

    def _canvas(buf):
        return _PyCanvas(buf)


def layout_key(cfg):
    return (W * 7 + H * 13 + int(cfg.X_MIN_MM * 10) * 17 + int(cfg.X_MAX_MM * 10) * 19
            + int(cfg.Y_MIN_MM * 10) * 23 + int(cfg.Y_MAX_MM * 10) * 29) & 0x7FFFFFFF


NEEDED = "XYZL"  # the only words the tracer looks at besides G/M


@micropython.native
def _fast_words(line):
    """Space-separated words ("G1 X10 Y5"), the usual PlotterFlow output, at a
    fraction of gcode.parse's cost; F, S, ... are skipped unparsed. None
    means: use gcode.parse."""
    if ";" in line or "(" in line:
        line = strip_comments(line)
    command = ""
    words = {}
    for token in line.split():
        letter = token[0]
        if letter >= "a":
            letter = letter.upper()
        if letter in NEEDED:
            try:
                words[letter] = float(token[1:])
            except ValueError:
                return None
        elif letter == "G" or letter == "M":
            number = token[1:]
            if not number.isdigit():
                return None  # G38.2, "M28 name", "G1X10" ...: full parser
            if not command:
                command = letter + str(int(number))
        elif not token[1:].isdigit():
            try:
                float(token[1:])  # F1.5, S-1 ... are fine; "F3000X5" is not
            except ValueError:
                return None
    return command, words


class Tracer:
    """Follows G-code lines like the controller does and draws pen-down moves."""

    def __init__(self, cfg):
        self.buf = bytearray(STRIDE * H)
        self.canvas = _canvas(self.buf)
        self.x0, self.y0 = cfg.X_MIN_MM, cfg.Y_MIN_MM
        sx = (W - 1) / (cfg.X_MAX_MM - cfg.X_MIN_MM)
        sy = (H - 1) / (cfg.Y_MAX_MM - cfg.Y_MIN_MM)
        self.scale = min(sx, sy)
        self.left = int((W - 1 - (cfg.X_MAX_MM - cfg.X_MIN_MM) * self.scale) / 2)
        self.z_threshold = cfg.PEN_Z_THRESHOLD
        self.mx = self.my = 0.0      # machine position (work origin at start)
        self.ox = self.oy = 0.0
        self.z = 1.0
        self.absolute = True
        self.unit = 1.0
        self.down = False
        self.lines = 0
        self.segments = 0

    def frame(self, cfg):
        """Work area in pixels: (x, y, w, h), y counted from the bottom row."""
        w = int((cfg.X_MAX_MM - cfg.X_MIN_MM) * self.scale + 0.5) + 1
        h = int((cfg.Y_MAX_MM - cfg.Y_MIN_MM) * self.scale + 0.5) + 1
        return self.left, 0, w, h

    @micropython.native
    def x_px(self, mx):
        return max(0, min(W - 1, int(self.left + (mx - self.x0) * self.scale + 0.5)))

    @micropython.native
    def y_px(self, my):
        return max(0, min(H - 1, int((my - self.y0) * self.scale + 0.5)))

    def feed(self, line):
        self.lines += 1
        parsed = _fast_words(line)
        if parsed is None:
            try:
                parsed = parse(line)
            except ValueError:
                return
        command, words = parsed[0], parsed[1]
        if not command:
            if not words:
                return
            command = "G1"
        if command in ("G0", "G1"):
            self._move(words)
        elif command == "G28":
            self._goto(0.0, 0.0)
        elif command == "G90":
            self.absolute = True
        elif command == "G91":
            self.absolute = False
        elif command == "G20":
            self.unit = INCH
        elif command == "G21":
            self.unit = 1.0
        elif command == "G92" or (command == "G10" and words.get("L") == 20):
            if "X" in words:
                self.ox = self.mx - words["X"] * self.unit
            if "Y" in words:
                self.oy = self.my - words["Y"] * self.unit
            if "Z" in words:
                self.z = words["Z"] * self.unit
                self.down = self.z <= self.z_threshold
        elif command == "M3":
            self.down = True
        elif command == "M5":
            self.down = False

    @micropython.native
    def _move(self, words):
        u = self.unit
        if "Z" in words:
            self.z = words["Z"] * u + (0.0 if self.absolute else self.z)
            self.down = self.z <= self.z_threshold
        if "X" in words or "Y" in words:
            wx, wy = self.mx - self.ox, self.my - self.oy
            tx = words["X"] * u + (0.0 if self.absolute else wx) if "X" in words else wx
            ty = words["Y"] * u + (0.0 if self.absolute else wy) if "Y" in words else wy
            self._goto(tx + self.ox, ty + self.oy)

    @micropython.native
    def _goto(self, mx, my):
        if self.down:
            self.canvas.line(self.x_px(self.mx), self.y_px(self.my), self.x_px(mx), self.y_px(my), 1)
            self.segments += 1
        self.mx, self.my = mx, my


class Thumbnails:
    def __init__(self, root, cfg):
        self.root = root.rstrip("/")
        self.cfg = cfg
        self.key = layout_key(cfg)

    def dir(self):
        return self.root + "/" + DIR

    def path(self, name):
        return self.dir() + "/" + name + ".bmp"

    def tracer(self):
        return Tracer(self.cfg)

    def save(self, name, tracer, source_size):
        try:
            os.mkdir(self.dir())
        except OSError:
            pass
        image = STRIDE * H
        header = struct.pack("<2sIHHIIiiHHIIiiII", b"BM", HEADER + image,
                             source_size & 0xFFFF, (source_size >> 16) & 0xFFFF, HEADER,
                             40, W, H, 1, 1, 0, image, self.key, 0, 2, 2)
        palette = b"\xff\xff\xff\x00\x00\x00\x00\x00"  # 0 = white paper, 1 = black ink
        tmp = self.path(name) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(header)
            f.write(palette)
            f.write(tracer.buf)
        final = self.path(name)
        try:
            os.remove(final)
        except OSError:
            pass
        os.rename(tmp, final)

    def _header_ok(self, head, source_size):
        if len(head) < HEADER or head[0:2] != b"BM":
            return False
        r1, r2 = struct.unpack("<HH", head[6:10])
        w, h = struct.unpack("<ii", head[18:26])
        key = struct.unpack("<i", head[38:42])[0]
        return w == W and h == H and key == self.key and (r1 | (r2 << 16)) == (source_size & 0xFFFFFFFF)

    def valid(self, name, source_size):
        try:
            with open(self.path(name), "rb") as f:
                return self._header_ok(f.read(HEADER), source_size)
        except OSError:
            return False

    def load(self, name, source_size):
        """Bitmap rows bottom-up (as stored), or None if missing or stale."""
        try:
            with open(self.path(name), "rb") as f:
                if not self._header_ok(f.read(HEADER), source_size):
                    return None
                buf = bytearray(STRIDE * H)
                if f.readinto(buf) != len(buf):
                    return None
                return buf
        except OSError:
            return None

    def remove(self, name):
        try:
            os.remove(self.path(name))
        except OSError:
            pass

    def rename(self, old, new):
        try:
            os.rename(self.path(old), self.path(new))
        except OSError:
            pass


class Builder:
    """Makes the thumbnail of a file already on the card, a few lines per call,
    so the button loop stays responsive."""

    def __init__(self, thumbs, sd, name, size):
        self.thumbs = thumbs
        self.name = name
        self.size = size
        self.tracer = thumbs.tracer()
        self.file = sd.open(name)
        self.done = False

    def step(self, budget_ms, clock, diff):
        start = clock()
        f = self.file
        while diff(clock(), start) < budget_ms:
            for _ in range(4):
                line = f.readline()
                if not line:
                    self.finish()
                    return True
                self.tracer.feed(line)
        return False

    def finish(self):
        self.close()
        self.thumbs.save(self.name, self.tracer, self.size)
        self.done = True

    def close(self):
        try:
            self.file.close()
        except Exception:
            pass
