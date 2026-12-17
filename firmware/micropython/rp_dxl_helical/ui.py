"""Three-button SD job menu on the 240x135 LCD.

UP/DOWN select a file, ENTER opens the confirmation, ENTER again starts the
job, UP/DOWN in the confirmation go back. While a job runs, holding ENTER for
CANCEL_HOLD_MS stops it (motion cleared, pen up, torque off).
"""

from clock import ticks_diff, ticks_ms
from colors import BLACK, BLUE, GREEN, GREY, RED, WHITE, YELLOW

# Every string is drawn with lcd.text2(): 16x16 cells, 15 columns, full width.
CELL = 16
COLS = 15
W = 240
H = 135
HEADER_H = 18           # title bar, text at y=1
LINE0 = 19              # first content line (top of an 18 px slot)
LINE_H = 18
LINES = 5               # content slots 19..109
FOOTER_Y = 118          # footer bar 118..134, text at y=119
LIST_TOP = LINE0 + LINE_H   # list rows below the position line
LIST_ROWS = 4
BREAKS = " _-./:"


def wrap(text, cols=COLS, max_lines=None):
    """Split text into lines of at most cols characters, preferring to break
    after a space or a file-name separator; the last kept line ends in '~'
    when text had to be cut."""
    lines = []
    while text:
        if len(text) <= cols:
            lines.append(text)
            break
        cut = cols  # hard break unless a separator is found below
        if text[cols] != " ":
            for i in range(cols, cols // 2, -1):
                if text[i - 1] in BREAKS:
                    cut = i
                    break
        lines.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:cols - 1] + "~"
    return lines


def line_y(slot):
    return LINE0 + slot * LINE_H + 1


class Buttons:
    """Debounced active-low buttons. read(name) -> True while pressed."""

    def __init__(self, read, debounce_ms=20, hold_ms=1000, clock=ticks_ms):
        self.read = read
        self.debounce = debounce_ms
        self.hold = hold_ms
        self.clock = clock
        self.state = {}
        for name in ("up", "down", "enter"):
            self.state[name] = [False, False, 0, False]  # raw, stable, changed, long_fired

    def poll(self):
        now = self.clock()
        events = []
        for name, s in self.state.items():
            raw = bool(self.read(name))
            if raw != s[0]:
                s[0] = raw
                s[2] = now
            if raw != s[1] and ticks_diff(now, s[2]) >= self.debounce:
                s[1] = raw
                if raw:
                    s[3] = False
                    if name != "enter":
                        events.append(name)
                elif name == "enter" and not s[3]:
                    events.append("enter")
            if name == "enter" and s[1] and not s[3] and ticks_diff(now, s[2]) >= self.hold:
                s[3] = True
                events.append("enter_long")
        return events


class UI:
    def __init__(self, lcd, buttons, app, clock=ticks_ms):
        self.lcd = lcd
        self.buttons = buttons
        self.app = app
        self.clock = clock
        self.screen = "list"
        self.files = []
        self.error = None
        self.index = 0
        self.top = 0
        self.message = ("", GREY, [])
        self.last_status = 0
        self.scroll_at = clock()
        self.reload()
        self.draw()

    # ----- data --------------------------------------------------------
    def reload(self):
        try:
            self.files = self.app.controller.sd.files()
            self.error = None
        except Exception as error:
            self.files = []
            self.error = "SD: " + str(error)
            self.app.controller.sd.unmount_hint()
        self.index = min(self.index, max(0, len(self.files) - 1))
        self._sync_selection()

    def _sync_selection(self):
        self.app.selected = self.files[self.index][0] if self.files else None
        self.scroll_at = self.clock()

    # ----- drawing -----------------------------------------------------
    def _text(self, text, x, y, colour):
        self.lcd.text2(text[:(W - x) // CELL], x, y, colour)

    def _header(self, title, colour=BLUE, right=""):
        d = self.lcd
        d.fill_rect(0, 0, W, HEADER_H, colour)
        room = COLS - len(right) - (1 if right else 0)
        self._text(title[:room], 0, 1, WHITE)
        if right:
            self._text(right, W - CELL * len(right), 1, WHITE)

    def _footer(self, text, colour=GREY):
        d = self.lcd
        d.fill_rect(0, FOOTER_Y, W, H - FOOTER_Y, BLACK)
        d.hline(0, FOOTER_Y, W, GREY)
        self._text(text, 0, FOOTER_Y + 1, colour)

    def _torque(self):
        return "TQ ON" if self.app.controller.backend.enabled else "TQ OFF"

    def _position_text(self):
        x, y = self.app.controller.work_position()
        for fmt in ("X{:.2f} Y{:.2f}", "X{:.1f} Y{:.1f}", "X{:.0f} Y{:.0f}"):
            text = fmt.format(x, y)
            if len(text) <= COLS:
                return text
        return text[:COLS]

    def _status_row(self):
        """Position line on the list screen (slot 0)."""
        self.lcd.fill_rect(0, LINE0, W, LINE_H, BLACK)
        self._text(self._position_text(), 0, line_y(0), GREY)

    def _name_text(self, name, selected):
        if len(name) <= COLS:
            return name
        if not selected:
            return name[:COLS - 1] + "~"
        span = len(name) - COLS + 1
        elapsed = ticks_diff(self.clock(), self.scroll_at) - 800
        offset = 0 if elapsed < 0 else (elapsed // 350) % span
        return name[offset:offset + COLS]

    def _list_row(self, row):
        d = self.lcd
        i = self.top + row
        y = LIST_TOP + row * LINE_H
        d.fill_rect(0, y, W, LINE_H, BLACK)
        if i >= len(self.files):
            return
        selected = i == self.index
        if selected:
            d.fill_rect(0, y, W, LINE_H, WHITE)
        self._text(self._name_text(self.files[i][0], selected), 0, y + 1,
                   BLACK if selected else WHITE)

    def _lines(self, items, first=0):
        """items: (text, colour) pairs, each already at most COLS wide."""
        for slot, (text, colour) in enumerate(items[:LINES - first]):
            self._text(text, 0, line_y(first + slot), colour)

    def draw(self):
        d = self.lcd
        d.fill(BLACK)
        if self.screen == "list":
            torque = self._torque()
            count = "{}/{}".format(self.index + 1, len(self.files)) if self.files else ""
            title = "SD " + count
            if len(title) + len(torque) + 1 > COLS:
                title = count
            self._header(title, BLUE, torque)
            self._status_row()
            if self.error:
                self._lines([(t, RED) for t in wrap(self.error, max_lines=3)], 1)
                self._footer("ENTER: retry")
            elif not self.files:
                self._lines([("No G-code file", YELLOW), (".gcode .gc .nc", GREY)], 1)
                self._footer("ENTER: reload")
            else:
                if self.index < self.top:
                    self.top = self.index
                elif self.index >= self.top + LIST_ROWS:
                    self.top = self.index - LIST_ROWS + 1
                for row in range(LIST_ROWS):
                    self._list_row(row)
                self._footer("UP/DN  ENT:open")
        elif self.screen == "confirm":
            name, size = self.files[self.index]
            self._header("Run this file?", YELLOW)
            items = [(t, WHITE) for t in wrap(name, max_lines=3)]
            items.append(("", WHITE))
            items.append(("{} bytes".format(size), GREY))
            self._lines(items)
            self._footer("ENT:go  UP:back", GREEN)
        elif self.screen == "run":
            job = self.app.job
            self._header("RUNNING", GREEN, self._torque())
            if job:
                self._lines([(t, WHITE) for t in wrap(job.name, max_lines=2)])
            self._run_lines()
            self._footer("HOLD ENT: STOP", RED)
        elif self.screen == "message":
            title, colour, items = self.message
            self._header(title, colour)
            self._lines(items)
            self._footer("ANY KEY: back")
        d.show()

    def _run_lines(self):
        """Slots 2..4 of the run screen: line number and position."""
        d = self.lcd
        job = self.app.job
        top = LINE0 + 2 * LINE_H
        d.fill_rect(0, top, W, 3 * LINE_H, BLACK)
        if job:
            self._text("line {}".format(job.line_no), 0, line_y(2), YELLOW)
        x, y = self.app.controller.work_position()
        self._text("X {:8.2f}".format(x), 0, line_y(3), WHITE)
        self._text("Y {:8.2f}".format(y), 0, line_y(4), WHITE)

    def _set_message(self, title, colour, text_items):
        self.message = (title, colour, text_items)
        self.screen = "message"

    # ----- loop --------------------------------------------------------
    def tick(self):
        for event in self.app.events:
            if event == "job_started":
                self.screen = "run"
                self.draw()
            elif event == "job_finished":
                job = self.app.last_job
                ok = job.result == "completed"
                colour = GREEN if ok else (YELLOW if job.result == "cancelled" else RED)
                items = [(t, WHITE) for t in wrap(job.name, max_lines=2)]
                items += [(t, colour) for t in wrap(job.result, max_lines=2)]
                items.append(("line {}".format(job.line_no), GREY))
                self._set_message("Finished" if ok else "Stopped", colour, items)
                self.draw()
            elif event == "files_changed" and self.screen == "list":
                self.reload()
                self.draw()
        self.app.events = []
        for event in self.buttons.poll():
            self._button(event)
        now = self.clock()
        if ticks_diff(now, self.last_status) >= 500:
            self.last_status = now
            if self.screen == "list":
                self._status_row()
                self.lcd.show_rows(LINE0, LINE_H)
            elif self.screen == "run":
                self._run_lines()
                self.lcd.show_rows(LINE0 + 2 * LINE_H, 3 * LINE_H)
        if self.screen == "list" and self.files and len(self.files[self.index][0]) > COLS:
            row = self.index - self.top
            if 0 <= row < LIST_ROWS and ticks_diff(now, self.scroll_at) > 800:
                self._list_row(row)
                self.lcd.show_rows(LIST_TOP + row * LINE_H, LINE_H)

    def _button(self, event):
        if self.screen == "run":
            if event == "enter_long":
                self.app.abort_job("cancelled")
            return
        if self.screen == "message":
            if event != "enter_long":
                self.screen = "list"
                self.reload()
                self.draw()
            return
        if self.screen == "confirm":
            if event in ("up", "down"):
                self.screen = "list"
                self.draw()
            elif event == "enter":
                try:
                    reply = self.app.start_job(self.files[self.index][0])
                except Exception as error:
                    reply = "error:" + str(error)
                if reply.startswith("error"):
                    self._set_message("Error", RED,
                                      [(t, WHITE) for t in wrap(reply, max_lines=LINES)])
                    self.draw()
            return
        # list
        if event == "up" and self.files:
            self.index = (self.index - 1) % len(self.files)
            self._sync_selection()
            self.draw()
        elif event == "down" and self.files:
            self.index = (self.index + 1) % len(self.files)
            self._sync_selection()
            self.draw()
        elif event == "enter":
            if self.error or not self.files:
                self.reload()
                self.draw()
            elif self.app.job is None and not self.app.controller.motion.busy():
                self.screen = "confirm"
                self.draw()
