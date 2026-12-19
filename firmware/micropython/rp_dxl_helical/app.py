"""Main-loop glue: USB bytes -> lines, SD job runner, motion ticks.

Kept free of machine-specific imports so the whole loop runs in host tests.
"""

from clock import ticks_diff
from servo_backend import ServoError

STOP_BYTE = 0x85
CANCEL_UPLOAD_BYTE = 0x18  # also the GRBL soft reset when no upload is running
STATUS_BYTE = 0x3F         # '?'  GRBL-style realtime commands for simple senders
HOLD_BYTE = 0x21           # '!'  (CardputerZero G-code Sender etc.). Ignored as
RESUME_BYTE = 0x7E         # '~'  realtime while an SD upload stores raw lines.
RESET_BANNER = "Grbl 1.1f ['$' for help] [PlotterFlow MicroPython XL330 Helical]"
MAX_LINE = 256
MAX_QUEUED_LINES = 8
ALLOWED_DURING_JOB = ("M114", "M115")
ALLOWED_DURING_HOLD = ("M114", "M115")
FILE_COMMANDS = ("M29", "M30", "M993")
QUERY_COMMANDS = ("M114", "M115", "M20")  # polling; not "the host is driving"
USB_QUIET_MS = 3000  # buttons may start a job this long after the last USB command


def _starts(line, prefixes):
    text = line.strip().upper()
    for prefix in prefixes:
        if text.startswith(prefix):
            return True
    return False


class Job:
    def __init__(self, sd, name):
        self.name = name
        self.file = sd.open(name)
        self.line_no = 0
        self.pending = None
        self.finishing = False
        self.result = None  # None while running, else message

    def close(self):
        try:
            self.file.close()
        except Exception:
            pass


class App:
    def __init__(self, controller, write):
        self.controller = controller
        self.write = write  # callable(str) sends one reply (may contain newlines)
        self.buffer = bytearray()
        self.lines = []
        self.job = None
        self.last_job = None  # finished job, for the UI
        self.events = []      # UI notifications
        controller.job_starter = self.start_job
        self.selected = None
        self.usb_at = None    # controller.now() of the last USB command line

    # ----- USB input ---------------------------------------------------
    def feed_bytes(self, data):
        for value in data:
            uploading = self.controller.sd.upload is not None
            if value == STOP_BYTE:
                self.stop("stopped by host")
            elif value == CANCEL_UPLOAD_BYTE:
                if self.controller.cancel_upload():
                    self.write("[MSG:SD upload cancelled]")
                    self.lines = []
                    self.buffer = bytearray()
                else:
                    self.reset()
            elif value == STATUS_BYTE and not uploading:
                self.write(self.status_report())
            elif value == HOLD_BYTE and not uploading:
                self.controller.motion.feed_hold()
            elif value == RESUME_BYTE and not uploading:
                self.controller.motion.resume()
            elif value in (10, 13):
                if self.buffer:
                    try:
                        self._push_line(bytes(self.buffer).decode())
                    except UnicodeError:
                        self.write("error:bad_encoding")
                    self.buffer = bytearray()
            elif len(self.buffer) < MAX_LINE:
                self.buffer.append(value)

    def _push_line(self, line):
        if not _starts(line, QUERY_COMMANDS):
            self.usb_at = self.controller.now()
        if len(self.lines) >= MAX_QUEUED_LINES:
            self.write("error:line_overflow")
            return
        self.lines.append(line)

    def stop(self, reason):
        homing = self.controller.homing is not None and self.job is None
        self.controller.stop()
        if homing:  # $H has not been answered yet
            self.write("error:home:cancelled")
        self.lines = []
        if self.job is not None:
            self._end_job(reason)

    def reset(self):
        """GRBL soft reset (Ctrl-X): drop everything, lift the pen, keep the
        position (the servos are absolute), then announce like GRBL so the
        sender knows the reset is done."""
        self.stop("reset")
        self.buffer = bytearray()
        self.write(RESET_BANNER)

    def state(self):
        m = self.controller.motion
        if m.hold:
            return "Hold:0" if m.v == 0.0 else "Hold:1"
        if m.busy() or self.job is not None or self.lines or not self.controller.idle():
            return "Run"
        return "Idle"

    def status_report(self):
        c = self.controller
        m = c.motion
        return "<{}|MPos:{:.3f},{:.3f},{:.3f}|FS:{},0|WCO:{:.3f},{:.3f},0.000>".format(
            self.state(), m.x, m.y, c.z, int(m.v * 60.0 + 0.5), c.ox, c.oy)

    def usb_busy(self):
        """True while a host is driving the plotter over USB: an SD upload,
        queued lines, USB-commanded motion, or a command in the last
        USB_QUIET_MS. The buttons must not start a job then."""
        c = self.controller
        if c.sd.upload is not None or self.lines:
            return True
        if self.job is None and not c.idle():
            return True
        if self.usb_at is not None:
            if ticks_diff(c.now(), self.usb_at) < USB_QUIET_MS:
                return True
            self.usb_at = None
        return False

    # ----- SD jobs -----------------------------------------------------
    def start_job(self, name=None, source="usb"):
        if self.job is not None:
            return "error:job_running"
        if source == "button" and self.usb_busy():
            return "error:usb_busy"
        name = name or self.selected
        if not name:
            return "error:no_file"
        if not self.controller.backend.enabled:
            self.controller.enable()
        self.job = Job(self.controller.sd, name)
        self.events.append("job_started")
        return "[MSG:SD job {} started]\nok".format(name)

    def abort_job(self, reason="cancelled"):
        if self.job is not None:
            self.stop(reason)

    def _end_job(self, result):
        job = self.job
        self.job = None
        job.close()
        job.result = result
        self.last_job = job
        self.controller.motion.stop()
        self.controller.pen.up()
        self.controller.backend.disable()
        self.events.append("job_finished")
        self.write("[MSG:SD job {} {} at line {}]".format(job.name, result, job.line_no))

    def _job_step(self):
        job = self.job
        if job.finishing:
            if self.controller.idle():
                self._end_job("completed")
            return
        if job.pending is None:
            line = job.file.readline()
            if not line:
                job.finishing = True
                return
            job.line_no += 1
            job.pending = line
        reply = self.controller.submit(job.pending)
        if reply is None:
            return
        job.pending = None
        if "error" in reply:
            self._end_job("error " + reply.split("error", 1)[1].lstrip(":"))

    # ----- loop --------------------------------------------------------
    def step(self, now_us=None):
        hold = self.controller.motion.hold
        if hold and not (self.lines and _starts(self.lines[0], ALLOWED_DURING_HOLD)):
            pass  # feed hold: nothing new starts (no pen moves) until '~'
        elif self.lines:
            line = self.lines[0]
            if self.job is not None and not _starts(line, ALLOWED_DURING_JOB):
                self.lines.pop(0)
                self.write("error:job_running")
            else:
                reply = self.controller.submit(line)
                if reply is not None:
                    self.lines.pop(0)
                    self.write(reply)
                    if _starts(line, FILE_COMMANDS):
                        self.events.append("files_changed")
        elif self.job is not None:
            self._job_step()
        self.controller.pen.tick(self.controller.now())
        sent = self.controller.motion.tick(now_us)
        try:
            self.controller.watch()
        except ServoError as error:
            self._servo_fault(str(error))
        return sent

    def _servo_fault(self, text):
        self.controller.pen.up()
        self.controller.disable()
        if self.job is not None:
            self._end_job("error servo:" + text)
        elif self.lines:
            self.lines.pop(0)  # its answer is the error
        self.write("error:servo:" + text)
